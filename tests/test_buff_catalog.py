import copy
import unittest
from unittest.mock import patch

from engine.buff_catalog import (
    INITIAL_BUFF_HANDLERS,
    buff_ids_for_status,
    describe_buff,
    load_buff_catalog,
    mapping_for,
    parse_buff_changes,
    parse_initial_buff_ids,
)
from engine.buff_diagnostics import _effect_context, build_buff_diagnostics, engine_buff_state
from engine.data_loader import ReplayBundle
from engine.models import StatusInstance, Unit
from engine.replay_compare import compare_bundle
from tools.audit_buffs import _walk


class BuffCatalogTests(unittest.TestCase):
    def test_initial_buff_parser_preserves_existing_inputs(self):
        self.assertEqual(parse_initial_buff_ids("31302,40200, x, -1"), [31302, 40200])
        self.assertEqual(parse_initial_buff_ids([31302, "40200", None]), [31302, 40200])
        self.assertEqual(parse_initial_buff_ids(None), [])

    def test_delta_parser_preserves_protocol_fields_without_treating_index_as_stacks(self):
        self.assertEqual(parse_buff_changes("1_40099_3,0_40167_2"), [
            {"raw": "1_40099_3", "buff_id": 40099,
             "protocol_fields": ["1", "40099", "3"], "valid": True},
            {"raw": "0_40167_2", "buff_id": 40167,
             "protocol_fields": ["0", "40167", "2"], "valid": True},
        ])
        self.assertFalse(parse_buff_changes("malformed")[0]["valid"])

    def test_mapping_distinguishes_status_from_execution_markers_and_unknowns(self):
        self.assertEqual(mapping_for(40099).canonical_status, "灵力枷锁")
        self.assertEqual(mapping_for(40167).kind, "marker")
        self.assertEqual(mapping_for(40167).canonical_status, "连携")
        self.assertEqual(mapping_for(40100).canonical_status, "灵力混乱")
        self.assertEqual(mapping_for(40100).kind, "unknown")
        self.assertEqual(mapping_for(500073).kind, "unknown")
        self.assertEqual(buff_ids_for_status("连携"), (40102, 40167))

    def test_existing_initial_handlers_are_the_only_whitelisted_ids(self):
        self.assertEqual(set(INITIAL_BUFF_HANDLERS), {31302, 40200, 41015, 41081, 41486})

    def test_client_catalog_is_loaded_once_and_labeled_on_demand(self):
        with patch("engine.buff_catalog.data_path") as data_path:
            data_path.return_value.exists.return_value = False
            load_buff_catalog.cache_clear()
            self.assertFalse(describe_buff(500073)["in_client_table"])
            self.assertFalse(describe_buff(500073)["in_client_table"])
            self.assertEqual(data_path.call_count, 1)
            load_buff_catalog.cache_clear()

    def test_blank_client_rows_are_not_reported_as_missing_ids(self):
        self.assertEqual(describe_buff(500073)["name"], "客户端表空名")
        self.assertTrue(describe_buff(500073)["in_client_table"])

    def test_diagnostic_delta_resolves_label_but_keeps_original_fields(self):
        with patch("engine.buff_catalog.load_buff_catalog", return_value={
                40099: {"名称": "通用-灵力枷锁", "描述": ""}}):
            changes = _effect_context({"0:10": {"ad_bfs": "0_40099_1"}})
        token = changes["0:10"]["ad_bfs"][0]
        self.assertEqual(token["raw"], "0_40099_1")
        self.assertEqual(token["buff_id"], 40099)
        self.assertEqual(token["label"], "40099·通用-灵力枷锁")
        self.assertEqual(token["canonical_status"], "灵力枷锁")

    def test_engine_buff_snapshot_is_separate_from_combat_state(self):
        unit = Unit(1, 99999, "unit", 0, 0, 0)
        unit.statuses.append(StatusInstance("灵力枷锁", remaining_turns=1))
        state = engine_buff_state(unit)
        self.assertEqual(state["statuses"][0]["name"], "灵力枷锁")
        self.assertEqual(state["no_damage"], 0)

    def test_passive_diagnostics_keep_raw_br_unchanged(self):
        raw = {"fr": [{"rl": [{"orrt": 2, "cti": 0, "cci": 1,
                               "cn": {"ad_bfs": "0_40167_9"},
                               "trl": [{"tti": 0, "tci": 1, "tn": {"bd_bfs": "1_40165_2"}}]}]}]}
        before = copy.deepcopy(raw)
        report = build_buff_diagnostics(raw, [], [], None)
        self.assertEqual(raw, before)
        self.assertEqual(report["events"][0]["orrt"], 2)
        self.assertEqual(report["events"][0]["effects"]["0:1"]["ad_bfs"][0]["buff_id"], 40167)

    def test_vigour_and_borrowed_form_context_preserves_separate_casts(self):
        raw = {"fr": [{"rl": [
            {"cti": 1, "cci": 8, "si": 201, "csn": 1, "pr": 1,
             "cn": {"att_vgs": "-130", "ab_vgs": "7303_180_8", "avg": 180,
                    "rl": [{"t": 1, "or": 11, "cr": 22, "cn": 123, "cu": "202"}]},
             "trl": [{"tti": 0, "tci": 8,
                      "tn": {"att_vgs": "50", "ab_vgs": "7303_-180_7",
                             "avg": 0, "att_hps": "0"}}]},
            {"cti": 1, "cci": 8, "si": 202, "csn": 1, "pr": 1,
             "cn": {"att_vgs": "-180", "avg": 0,
                    "rl": [{"t": 1, "or": 22, "cr": 11}, {"t": 1, "or": 11, "cr": 11}]},
             "trl": [{"tti": 0, "tci": 8, "tn": {"att_hps": "-42"}}]},
        ]}]}
        original = copy.deepcopy(raw)
        opening, followup = build_buff_diagnostics(raw, [], [], None)["events"]
        self.assertEqual(raw, original)
        self.assertEqual(opening["cast"], {"actor": "1:8", "skill_id": 201, "round": 1, "pr": 1})
        self.assertEqual(opening["cast_fields"]["1:8"]["forms"][0]["cr"], 22)
        self.assertEqual(opening["cast_fields"]["0:8"]["att_vgs"], "50")
        self.assertEqual(opening["cast_fields"]["0:8"]["ab_vgs"], "7303_-180_7")
        self.assertEqual(opening["cast_fields"]["0:8"]["att_hps"], "0")
        self.assertEqual(followup["cast"]["skill_id"], 202)
        self.assertEqual(followup["cast_fields"]["1:8"]["forms"], [{"or": 22, "cr": 11}])
        self.assertEqual(followup["cast_fields"]["0:8"]["att_hps"], "-42")

    def test_default_comparison_never_loads_catalog_and_diagnostic_is_behavior_neutral(self):
        ally = Unit(1, 99998, "ally", 0, 0, 0, atk=1_000_000, hp=10_000)
        enemy = Unit(2, 99999, "enemy", 1, 0, 0, hp=10_000)
        bundle = ReplayBundle("fixture", "", 0, [ally], [enemy], None, None, 2, 1,
                              {"or": {"team": []}, "fr": []})
        with patch("engine.buff_catalog.load_buff_catalog", side_effect=AssertionError("eager catalog")):
            ordinary = compare_bundle(copy.deepcopy(bundle))
        diagnostic = compare_bundle(copy.deepcopy(bundle), buff_diagnostics=True)
        self.assertNotIn("buff_diagnostics", ordinary)
        self.assertEqual(ordinary["engine_winner"], diagnostic["engine_winner"])
        self.assertEqual(ordinary["first_divergence"], diagnostic["first_divergence"])
        for action in diagnostic["engine_trace"]:
            for state in action["state_after"].values():
                state.pop("buffs")
        self.assertEqual(ordinary["engine_trace"], diagnostic["engine_trace"])

    def test_audit_includes_all_nested_delta_nodes_and_counts_tokens_not_indices(self):
        raw = {"records": [{"cts": [{"bfs": "40099,40165"}],
                            "cn": {"bd_bfs": "1_40099_99"},
                            "prl": [{"ad_bfs": "0_40167_5"}]}]}
        self.assertEqual(list(_walk(raw)), [40099, 40165, 40099, 40167])


if __name__ == "__main__":
    unittest.main()
