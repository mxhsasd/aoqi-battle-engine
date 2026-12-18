"""无对局重跑的验收器反例测试。"""
import copy
import unittest

from tools.compare_suite import fingerprint, guard_results, make_payload
from tools.regress_shape import battle_r


class SuiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        cls.payload = json.loads(Path('work/baseline_91b1e5c.details.json').read_text(encoding='utf-8'))
        reference = json.loads(Path('work/gate_unified.json').read_text(encoding='utf-8'))
        cls.guard = dict(reference['historical_shape'])
        cls.guard['basis'] = dict(reference['observation']['basis'], seed=42, cases=reference['observation']['cases'])

    def run_guard(self, data):
        # 同一对象的真实内存状态，而非重新解包后的键集合差异。
        return guard_results(data, self.guard)

    def change_both(self, key, value, index=0):
        data = copy.deepcopy(self.payload)
        data['results'][index][key] = value(copy.deepcopy(data['results'][index][key]))
        data['comparable'][index][key] = data['results'][index][key]
        return data

    def test_saved_payloads_are_mirrored(self):
        for name in ('results', 'comparable'):
            self.assertEqual(len(self.payload[name]), 303)
        self.assertEqual(len({fingerprint(row) for row in self.payload['results']}), 303)

    def test_same_observation_identity_and_r(self):
        rows = self.run_guard(self.payload)
        self.assertEqual(len(rows), 303)
        self.assertAlmostEqual(battle_r(rows[61]), .9999351716999875, places=12)

    def test_rejects_wrong_seed(self):
        data = self.change_both('seed', lambda value: 43)
        with self.assertRaisesRegex(ValueError, 'seed'):
            self.run_guard(data)

    def test_rejects_winner_inconsistent_with_actual_winner(self):
        data = self.change_both('engine_winner', lambda value: 2)
        with self.assertRaisesRegex(ValueError, '胜负标记'):
            self.run_guard(data)

    def test_rejects_changed_input_profile(self):
        data = self.change_both('profile', lambda value: {})
        with self.assertRaisesRegex(ValueError, 'profile'):
            self.run_guard(data)

    def test_rejects_changed_comparable_only(self):
        data = copy.deepcopy(self.payload)
        data['results'][0]['profile'] = {}
        with self.assertRaisesRegex(ValueError, '逐行不一致'):
            self.run_guard(data)

    def test_rejects_duplicate_identity(self):
        data = copy.deepcopy(self.payload)
        data['results'][1] = copy.deepcopy(data['results'][0])
        data['comparable'][1] = copy.deepcopy(data['comparable'][0])
        with self.assertRaisesRegex(ValueError, '重复身份'):
            self.run_guard(data)

    def test_rejects_missing_report_before_passing_observed_cases(self):
        data = copy.deepcopy(self.payload)
        data['results'].pop()
        data['comparable'].pop()
        with self.assertRaisesRegex(ValueError, '汇总报告数|成功报告总数'):
            self.run_guard(data)

    def test_rejects_changed_official_trace(self):
        data = self.change_both('official_trace', lambda value: value[:-1])
        with self.assertRaisesRegex(ValueError, '官方轨迹'):
            self.run_guard(data)

    def test_new_structured_run_is_same_identity_and_preserves_three_hp_players(self):
        baseline = self.payload['results'][0]
        # Synthetic brief trace exercises real identity fields, not old ad hoc arrays.
        bundle = {k: copy.deepcopy(baseline[k]) for k in ('profile', 'stats_provenance', 'path', 'seed', 'scene', 'official_winner', 'engine_winner', 'winner_matches', 'official_trace', 'engine_trace', 'report_index', 'loaded_report_index', 'trial', 'first_divergence')}
        fresh = make_payload([bundle], [], seed=42)['results'][0]
        self.assertEqual(battle_r(fresh), battle_r(baseline))
        self.assertEqual(fresh['profile'], baseline['profile'])


if __name__ == '__main__':
    unittest.main()
