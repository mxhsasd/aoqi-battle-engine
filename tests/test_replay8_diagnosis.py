import json
import unittest
from pathlib import Path

from engine.data_loader import load_battle_from_replay
from engine.replay_compare import compare_bundle


ROOT = Path(__file__).resolve().parent.parent


class Replay8DiagnosisTests(unittest.TestCase):
    def test_initial_battle_buff_ids_are_preserved_as_raw_metadata(self):
        replay = Path(__file__).parent / 'fixtures' / 'replay8_luyin_seal_diagnosis.json'
        bundle = load_battle_from_replay(str(replay))
        by_id = {u.uid: u for u in bundle.team0_units + bundle.team1_units}
        self.assertEqual(by_id[3384].initial_buff_ids, [42596, 500073])
        self.assertEqual(by_id[3215].initial_buff_ids, [41054, 500074])
        self.assertEqual(by_id[3219].initial_buff_ids, [500074])

    def test_action_sequence_matches_with_documented_seal_boundary(self):
        replay = Path(__file__).parent / 'fixtures' / 'replay8_luyin_seal_diagnosis.json'
        profile = json.loads((ROOT / 'data' / 'profiles' / 'replay8_turn_order_diagnosis.json').read_text(encoding='utf-8'))
        result = compare_bundle(load_battle_from_replay(str(replay)), profile=profile)

        official = [(tuple(a['actor']), a['skill_id']) for a in result['official_trace']]
        engine = [(tuple(a['actor']), a['skill_id']) for a in result['engine_trace']]
        self.assertEqual(result['official_actions'], 9)
        self.assertEqual(result['engine_actions'], 9)
        self.assertEqual(engine, official)
        self.assertTrue(result['winner_matches'])


if __name__ == '__main__':
    unittest.main()
