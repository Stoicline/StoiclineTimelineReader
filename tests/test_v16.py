import unittest
from unittest.mock import Mock
from stoiclinetimelinereader.state_machine import Machine
from stoiclinetimelinereader.resweep import reconcile_run
from stoiclinetimelinereader.operation import resolve_exits


class Operations(unittest.TestCase):
    def test_debits(self):
        for gap in (.1,.2,.3,.5):
            for slot in (1,2):
                m=Machine(defer=True)
                out=[]
                for t,c,r in [(0,8,[]),(.1,5,[]),(.15,5,[1]),(.1+gap,3,[]),(.16+gap,3,[slot])]:
                    out.extend(m.step(dict(t=t,cost=c,selected=None,rotations=r,clock=None,clock_score=0)))
                out+=m.settle(2,True)
                self.assertEqual([(e['skill_slot'],e['estimated_skill_cost']) for e in out],[(1,3),(slot,2)])

    def test_split_aggregate(self):
        def cast(t,i,a,b):
            return dict(video_timestamp=t,battle_id=1,state='CAST_CONFIRMED',skill_slot=i,
                        cost_before=a,cost_after=b,estimated_skill_cost=a-b,detection_evidence=['drop','persistent','rotation'])
        events=[cast(1.1,2,8,1)]
        self.assertTrue(reconcile_run(events,[cast(1,1,8,4),cast(1.1,2,4,1)],{},Mock(),[0]))
        self.assertEqual([e['skill_slot'] for e in events],[1,2])

    def test_switch(self):
        e=dict(video_timestamp=1,skill_slot=1,state='CANCELLED',detection_evidence=['deselected'])
        resolve_exits([dict(t=1,visible=True,selected=2,scene={'pause':False},cards=['normal']*3,cost=3)],[e])
        self.assertEqual(e['operation_state'],'SWITCHED')
        self.assertEqual(e['state'],'UNCERTAIN')

class Fields(unittest.TestCase):
    def test_cost(self):
        from stoiclinetimelinereader.axis import cost
        e=dict(video_timestamp=1,cost_before_timestamp=.9,cost_before=.5,cost_after=-2.4,
               detection_evidence=['persistent'],state='CAST_CONFIRMED')
        cost(e,[(i/10,(i-4)/10,False) for i in range(4,10)])
        self.assertEqual((e['observed_net_drop'],e['estimated_actual_cost']),(2.9,3))
        cost(e,[],True)
        self.assertIsNone(e['estimated_actual_cost'])

    def test_speed(self):
        from stoiclinetimelinereader.axis import interpolate
        self.assertEqual(interpolate(.5,[(0,120),(1,117)]),'01:58.500')
        self.assertIsNone(interpolate(.5,[(0,120),(1,145)]))


class Returns(unittest.TestCase):
    def test_flash_bridge(self):
        from stoiclinetimelinereader.operation import target
        import numpy as np
        def row(t,level,touch=0):
            return t,[False]*3,[np.full((10,14),v,'uint8') for v in (level,75,70)],[touch,0,0]
        seq=[row(.83,110,.17),row(.865,130,.24),row(1.08,195),row(1.12,196)]
        self.assertIsNone(target(seq,1))
        seq.insert(2,row(.9,244))
        self.assertEqual(target(seq,1),(1,.865,1.08,'touch_flash'))

    def test_hud_recovery(self):
        from stoiclinetimelinereader.resweep import triggers,recover_interrupted
        frames=[dict(t=t,visible=live,cost=6 if live else None,cards=['normal']*3,rotations=[])
                for t,live in [(0,True),(.1,False),(1,False),(2,True),(2.1,True)]]
        self.assertEqual([s for _,_,s in triggers(frames)],['hud_loss','hud_return'])
        hit=dict(video_timestamp=1.9,detection_evidence=['drop','persistent','touch_flash','icon_exit'],
                 skill_slot=1,state='CAST_CONFIRMED')
        events=[]
        for _ in range(2):
            recover_interrupted(events,[hit],{'reasons':['hud_return']},Mock(),[0])
        self.assertEqual(len(events),1)


class ClockPrecision(unittest.TestCase):
    def test_truncated_then_decimal(self):
        from stoiclinetimelinereader.chronology import timeline
        frames=[dict(t=i/10,visible=True,scene={'pause':False},clock=v,clock_score=.9)
                for i,v in enumerate(['01:12','01:12.533','01:12.800','01:13.100'])]
        self.assertEqual([x['clock'] for x in timeline(frames,[0])],['01:12','01:12.533',None,None])

    def test_second_transition_and_pause(self):
        from stoiclinetimelinereader.axis import project
        from pathlib import Path
        import tempfile,json
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            logs=root/'logs'
            logs.mkdir()
            def evaluate(pause=False,edit=False):
                records=[dict(t=i/10,visible=True,scene={'pause':pause and i==4},cost=4)
                         for i in range(10)]
                points=[dict(source='observed',clock='01:03' if i<2 else '01:02' if i<8 else '01:01')
                        for i in range(10)]
                for name,items in [('clock',points),('trace',records)]:
                    (logs/(name+'.jsonl')).write_text(''.join(json.dumps(x)+'\n' for x in items))
                e=dict(battle_id=1,state='CAST_CONFIRMED',video_timestamp=.5,game_remaining_time='01:02',
                       time_source='observed',detection_evidence=[])
                events=[e]
                if edit:
                    events.append(dict(e,video_timestamp=.3,game_remaining_time='01:02.600',
                                       time_source='manually_corrected',manual_clock=True))
                for _ in range(2):
                    project(root,events,{'battle_starts':[0]})
                return e
            self.assertEqual(evaluate()['game_remaining_time'],'01:02.417')
            self.assertEqual(evaluate()['time_source'],'inferred')
            self.assertEqual(evaluate()['observed_clock'],'01:02')
            self.assertEqual(evaluate(True)['time_source'],'observed')
            self.assertEqual(evaluate(edit=True)['game_remaining_time'],'01:02.333')


class ExtendedMeter(unittest.TestCase):
    def test_saturated_rail_requires_dividers_and_fill(self):
        from stoiclinetimelinereader.signed import extended
        import numpy as np
        img=np.zeros((12,288,3),'uint8')
        img[:,:253]=(248,182,30)
        self.assertIsNone(extended(img,(0,0,240,12)))
        for i in range(1,11):
            img[:,23*i-1:23*i+1]=0
        self.assertIsNotNone(extended(img,(0,0,240,12)))
        img[:,230:]=0
        self.assertIsNone(extended(img,(0,0,240,12)))

    def test_net_and_human_cost_are_separate(self):
        from stoiclinetimelinereader.axis import cost
        e=dict(state='CAST_CONFIRMED',video_timestamp=1,cost_before_timestamp=.9,
               cost_before=10.,cost_after=8.79,detection_evidence=['persistent','drop'],
               rail_before=dict(value=10.957,offset=-1.4,pitch=23.309,end=256))
        cost(e,[])
        self.assertEqual(e['observed_net_drop'],1.846)
        self.assertEqual(e['extended_rail']['original_after'],8.79)
        e.update(estimated_actual_cost=2,cost_source='manually_corrected')
        cost(e,[])
        self.assertEqual((e['estimated_actual_cost'],e['observed_net_drop']),(2,1.846))
