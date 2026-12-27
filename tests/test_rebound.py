"""The fixture contains relative PTS, strip state, slot and neighbour
brightness, EMPTY correlation/position and texture, not video pixels."""
import json
from pathlib import Path
import unittest
from stoiclinetimelinereader.rebound import candidates,proof


class DelayedExit(unittest.TestCase):
    def setUp(self):
        self.samples=json.loads(Path(__file__).with_name('rebound_samples.json').read_text())
        self.debit=.202062
        self.exit=.808313

    def check(self):
        return proof(self.samples,[self.debit],0,self.debit,self.exit)

    def test_first_confirmation_is_the_axis_anchor(self):
        r=self.check()
        self.assertEqual(r['selection_end_timestamp'],0)
        self.assertAlmostEqual(r['cost_change_timestamp'],self.debit)
        self.assertAlmostEqual(r['card_change_timestamp'],self.exit)
        self.assertLess(r['rebound_timestamp'],r['card_change_timestamp'])
        self.assertLess(r['card_change_timestamp'],r['empty_timestamp'])
        self.assertLess(r['empty_timestamp'],r['refill_timestamp'])

    def test_cancel_without_debit(self):
        self.assertIsNone(proof(self.samples,[],0,self.debit,self.exit))

    def test_rapid_debits_never_claimed(self):
        for gap in (.1,.2,.3,.5):
            with self.subTest(gap=gap):
                self.assertIsNone(proof(self.samples,[self.debit,self.debit+gap],0,self.debit,self.exit))

    def test_second_targeting_or_switch(self):
        for row in self.samples:
            if row[0]>.3 and row[1]=='self':
                row[3]=80
        self.assertIsNone(self.check())
        self.setUp()
        self.samples[17][1]='other'
        self.assertIsNone(self.check())

    def test_require_flash_and_exit_and_refill(self):
        for missing in ('flash','empty','refill','gap'):
            self.setUp()
            if missing=='gap':
                del self.samples[11:17]
            for row in self.samples:
                if missing=='flash' and 0<=row[0]<.15:
                    row[2]=110
                if missing=='empty':
                    row[4]=0
                if missing=='refill':
                    row[7]=0
            self.assertIsNone(self.check(),missing)

    def test_keep_unrelated_operations(self):
        for slot in (1,2,3):
            first=dict(video_timestamp=20,state='UNCERTAIN',battle_id=2,
                       skill_slot=slot,detection_evidence=['deselected'])
            charge=dict(first,video_timestamp=20.2,skill_slot=None,detection_evidence=['drop','persistent'])
            tail=dict(first,video_timestamp=20.8,state='CANCELLED')
            self.assertEqual(len(list(candidates([first,charge,tail]))),1)
            for altered in (dict(charge,skill_slot=slot),dict(charge,state='CAST_CONFIRMED'),
                            dict(charge,detection_evidence=['zero_badge','banner_onset','rotation']),
                            dict(charge,battle_id=1)):
                self.assertFalse(list(candidates([first,altered,tail])))
