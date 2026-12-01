import copy
import unittest
from pathlib import Path
from tools.trial_damage_audit import audit

class FirstExchangeAuditTests(unittest.TestCase):
    def test_same_outcome_audit_labels_injection_and_preserves_profile(self):
        profile={'label':'test','duola_rules':'local_legacy','stats_source':'swf_trial_set3'}
        saved=copy.deepcopy(profile)
        result=audit(str(Path(__file__).parent/'fixtures/trial_zhengyi_duola.json'),profile)
        self.assertEqual(result['mode'],'diagnostic_first_exchange_forced_observed_flags')
        self.assertEqual(profile,saved)
        self.assertEqual(len(result['rows']),2)
        self.assertTrue(result['rows'][1]['block'])
        self.assertEqual(result['rows'][1]['observed_damage'],956318)
        # Small numeric difference remains visible; never replace observed with simulation.
        self.assertLess(abs(result['rows'][1]['difference']),10)
        self.assertGreater(result['rows'][0]['difference'],100000)

    def test_multi_unit_replay_rejected(self):
        with self.assertRaises(ValueError):audit(str(Path(__file__).parent/'fixtures/trial_luyin_3v3.json'),{'label':'test'})

if __name__=='__main__':unittest.main()
