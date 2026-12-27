import unittest
from .test_v14 import sample
from stoiclinetimelinereader.segments import boundaries

class SegmentTests(unittest.TestCase):
    def test_false_resets(self):
        for at,old,new in [(119.9,'01:06','06:50'),(149.63,'01:04','04:50')]:
            for pause in (True,False):
                rows=[sample(at+i/10,clock=old if i<0 else new,pause=pause and i>=0)
                      for i in range(-5,7)]
                self.assertEqual(len(boundaries(rows)[0]),1)

    def test_reopen_without_clock(self):
        data=[sample(41),sample(43.3,False,pause=True)]
        data.extend(sample(t,False,result=True) for t in (55,56,57))
        self.assertEqual(boundaries(data+[sample(59.7)])[0],[41,59.7])

class FusionTests(unittest.TestCase):
    def test_crab_final_slot(self):
        from stoiclinetimelinereader.resweep import fuse
        from unittest.mock import Mock
        old=dict(skill_slot=2,video_timestamp=171.6,estimated_skill_cost=3.05,
                 state='CAST_CONFIRMED',detection_evidence=['drop','persistent','stable_replacement'])
        new=dict(old,skill_slot=3,estimated_skill_cost=3.,detection_evidence=['drop','persistent','rotation'])
        report={}
        result=[old,dict(old,video_timestamp=171.8,skill_slot=3,state='UNCERTAIN',detection_evidence=['rotation'])]
        fuse(result,[new],report,Mock())
        self.assertEqual([e['skill_slot'] for e in result],[3])
        self.assertEqual(report['fusion'][0]['original']['skill_slot'],2)

class AssignmentTests(unittest.TestCase):
    def test_optional_and_ties(self):
        from stoiclinetimelinereader.association import assign
        self.assertEqual(assign([0],[1,2],lambda a,b:1),[])
        self.assertEqual(assign([1,2],[3,4],lambda a,b:1),[(1,3),(2,4)])

    def test_cancel_cannot_steal_debit(self):
        from stoiclinetimelinereader.state_machine import Machine
        m=Machine(defer=True)
        events=[]
        for t,c,s,r in [(0,8,2,[]),(.1,8,3,[]),(.5,8,3,[]),(.6,5,None,[]),(.8,5,None,[3])]:
            events+=m.step(dict(t=t,clock=None,clock_score=0,selected=s,cost=c,rotations=r))
        events+=m.settle(2,True)
        self.assertEqual([e['skill_slot'] for e in events if e['state']=='CAST_CONFIRMED'],[3])

class RecoveryTests(unittest.TestCase):
    def test_weak_reappearance(self):
        weak=dict(sample(58.3),cost=None)
        rows=[sample(41),sample(43,False,pause=True)]+[sample(t,False,result=True) for t in (55,56,57)]
        self.assertEqual(boundaries(rows+[weak,sample(59.7)])[0],[41,59.7])

    def test_occlusion_requests(self):
        from stoiclinetimelinereader.resweep import triggers,merge
        rows=[dict(t=i*.1,visible=v,cost=8 if i<3 else 2 if v else None,
                   cards=['normal']*3,rotations=[],changes=[0]*3) for i,v in enumerate([1,1,1,0,0,1])]
        windows=merge(triggers(rows),0,2)
        self.assertEqual(len(windows),1)
        self.assertIn('recovery',windows[0][2])

class ClockTests(unittest.TestCase):
    def test_quarantine_and_alternative(self):
        from stoiclinetimelinereader.chronology import timeline
        rows=[dict(sample(t,clock=v),clock_score=.99) for t,v in
              [(0,'01:04.500'),(.1,'04:50'),(.2,'06:50'),(.3,'01:04.000'),(.4,'00:79')]]
        rows[1]['clock_candidates']=[('01:04.300',.84)]
        r=list(timeline(rows,[0]))
        self.assertEqual(r[1]['clock'],'01:04.300')
        self.assertEqual(r[2]['source'],'inferred')
        self.assertEqual(r[-1]['source'],'unknown')

class BurstTests(unittest.TestCase):
    def test_native_run_replaces_late_debit_once(self):
        from stoiclinetimelinereader.resweep import reconcile_run
        from unittest.mock import Mock
        def event(t,slot,before,after):
            return dict(battle_id=1,video_timestamp=t,skill_slot=slot,state='CAST_CONFIRMED',
                        cost_before=before,cost_after=after,estimated_skill_cost=before-after,
                        detection_evidence=['native_pts','persistent','drop','rotation'])
        old=[event(112.833,1,9,5),event(113.105,2,5,2),event(113.715,2,2,0)]
        new=[event(112.833,3,9,5),event(113.071,1,5,2),event(113.342,2,2,0)]
        record={'reasons':['adjacent']}
        self.assertTrue(reconcile_run(old,new,record,Mock(),[3]))
        self.assertEqual([e['skill_slot'] for e in old],[3,1,2])
        self.assertEqual(len(record['original']),3)

    def test_unknown_or_ambiguous_debit(self):
        from stoiclinetimelinereader.resweep import fuse
        from unittest.mock import Mock
        event=dict(state='UNCERTAIN',skill_slot=None,estimated_skill_cost=2,
                   video_timestamp=1.,detection_evidence=['drop','persistent'])
        report={}
        fuse([event],[dict(event,skill_slot=1),dict(event,skill_slot=3)],report,Mock())
        self.assertIsNone(event['skill_slot'])
        self.assertTrue(all(d['decision']=='ambiguous' for d in report['fusion']))

    def test_recovery_with_two_stable_observations(self):
        from stoiclinetimelinereader.resweep import triggers
        rows=[dict(t=t,visible=t<52.6 or t>=53.9,cost=c,selected=None,
                   rotations=[],cards=['normal']*3,changes=[0]*3)
              for t,c in [(52.1,10),(52.2,10),(52.3,None),(52.6,None),(53.9,2)]]
        self.assertTrue(any(l<52.933 and r>53.6 and why=='recovery' for l,r,why in triggers(rows)))

    def test_no_interpolation_across_pause(self):
        from stoiclinetimelinereader.chronology import timeline
        rows=[dict(sample(t,clock=v,pause=t==.1),clock_score=.9)
              for t,v in [(0,'01:04.000'),(.1,'04:50'),(.2,'01:04.000')]]
        self.assertEqual(list(timeline(rows,[0]))[1]['source'],'unknown')
