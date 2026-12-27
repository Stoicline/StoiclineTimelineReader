import unittest
from stoiclinetimelinereader.state_machine import Machine,State


class TestMachine(unittest.TestCase):
    def run_rows(self,*rows):
        m=Machine()
        events=[]
        for t,c,r,s in rows:
            f=dict(t=t,cost=c,selected=s,rotations=r,clock=None,clock_score=0)
            events+=m.step(f)
        return events+m.interrupt(f)

    def test_growth_cap(self):
        self.assertFalse(self.run_rows(*[(i/10,min(10,i/10),[],None) for i in range(120)]))

    def test_drop_only(self):
        e,=self.run_rows((0,6,[],None),(.1,3,[],None),(.2,3,[],None))
        self.assertEqual(e['state'],State.UNCERTAIN)

    def test_noise(self):
        events=self.run_rows((0,6,[],None),(.1,5.9,[],None),(.2,3,[],None),(.3,6,[2],None))
        self.assertTrue(all(e['review_required'] for e in events))

    def test_cancel_long_hold(self):
        e,=self.run_rows((0,5,[],1),(6,7,[],1),(6.2,7,[],None))
        self.assertEqual(e['state'],State.CANCELLED)

    def test_rapid(self):
        es=self.run_rows((0,8,[],None),(.1,5,[],None),(.2,2,[1],None),(.3,2,[3],None))
        self.assertEqual([e['skill_slot'] for e in es],[1,3])
        self.assertTrue(all(e['state']==State.CAST_CONFIRMED for e in es))

    def test_delay(self):
        e,=self.run_rows((0,8,[],2),(.1,4,[],None),(.8,4.4,[2],None))
        self.assertEqual(e['state'],State.CAST_CONFIRMED)
        self.assertEqual(e['estimated_skill_cost'],4)

    def test_cut(self):
        e,=self.run_rows((0,7,[],None),(.1,5,[],None))
        self.assertTrue(e['review_required'])

    def test_selection_lingers(self):
        e,=self.run_rows((0,8,[],1),(.1,5,[],1),(.2,5,[1],1),(.3,5,[],None))
        self.assertEqual(e['state'],State.CAST_CONFIRMED)
