"""Replay26 after-action-five causal diagnostics; never edits production sources.

All state interventions are deliberately non-production hypotheses. Disabling
300% damage is NOT a proposed mechanic. A nine-action run is not an exact match.
The optional JSON output is create-only, so existing audit evidence is preserved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import engine.runner as runner
from engine.data_loader import load_battle_from_replay
from engine.profiles import apply_profile
from engine.replay_compare import first_divergence, official_actions, simulated_actions
from engine.skills.bwiki_auto import BwikiAutoHandler

PROFILE = ROOT / "data/profiles/all_lingchu_swf_longzun_aux_experiment.json"
REPLAY = ROOT.parent / "战斗回放26.json"
SOURCE_PATHS = [ROOT / name for name in (
    "engine/profiles.py", "engine/skills/bwiki_auto.py", "engine/skills/core_pets.py",
    "engine/runner.py", "engine/damage.py", "engine/soul.py",
)]
MODES = (
    ("baseline", False, None, False),
    ("skip_300_diagnostic", True, None, False),
    ("tali_settled_zero_guard", False, 0.0, False),
    ("skip_300_tali_settled_zero_guard", True, 0.0, False),
    ("tali_settled_guard18", False, 0.18, False),
    ("skip_300_tali_settled_guard18", True, 0.18, False),
    ("skip_300_resist165_diagnostic", True, None, True),
)


def hashes(paths):
    return {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


def sequence(trace):
    return [{"actor": row["actor"], "skill": row["skill_id"], "pr": row["pr"]}
            for row in trace]


def first_structure(expected, actual, start=0):
    def key(row):
        return (tuple(row["actor"]), row["skill_id"],
                tuple(hit["key"] for hit in row["targets"]))
    for n in range(start, min(len(expected), len(actual))):
        if key(expected[n]) != key(actual[n]):
            return {"action": n + 1, "official": key(expected[n]), "engine": key(actual[n])}
    if len(expected) != len(actual):
        return {"action": min(len(expected), len(actual)) + 1, "field": "length"}
    return None


def run(index, mode, skip_300, settled_guard, resist):
    bundle = load_battle_from_replay(str(REPLAY), index)
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    if resist:
        profile["resist_overrides"] = {"1:3404": 165}
    applied = apply_profile(bundle, profile)
    if settled_guard is not None:
        tali = next(u for u in bundle.team1_units if u.uid == 3355)
        tali.star_guard_mode = "settled_before_shield"
        tali.star_guard_rate = settled_guard
    original_aux = BwikiAutoHandler._longzun_aux_strike
    original_hit = runner.strike
    ji_hits = []
    suppressed = []

    def auxiliary(engine, unit, target, mult_pct, source):
        if skip_300 and mult_pct == 300.0:
            suppressed.append({"actor": [unit.team_id, unit.uid],
                               "target": [target.team_id, target.uid], "source": source})
            return None
        return original_aux(engine, unit, target, mult_pct, source)

    def direct_hit(attacker, target, mult_pct, *args, **kwargs):
        before = {"atk_def": attacker.effective_atk_and_def(target, kwargs.get("attack_type")),
                  "shield_before": target.shield_att, "hp_before": target.hp,
                  "damage_reduction": target.get_total_dmg_red(),
                  "guard_rate": target.star_guard_rate, "hero_reduction": target.hero_dmg_red,
                  "countered": kwargs.get("countered"), "weak": kwargs.get("weak"),
                  "vigour_used": kwargs.get("vigour_used")}
        hit = original_hit(attacker, target, mult_pct, *args, **kwargs)
        if attacker.uid == 3375 and target.uid == 3355:
            ji_hits.append(dict(before, mult=hit.mult_pct, raw=hit.raw,
                                hp_damage=hit.to_hp, shield_damage=hit.absorbed_att,
                                logs=list(hit.log)))
        return hit

    with patch.object(BwikiAutoHandler, "_longzun_aux_strike", staticmethod(auxiliary)), \
            patch.object(runner, "strike", direct_hit):
        engine = runner.BattleEngine(
            bundle.team0_units, bundle.team1_units, bundle.soul0, bundle.soul1,
            team0_speed=bundle.team0_speed, team1_speed=bundle.team1_speed,
            challenge=bundle.challenge, rng=random.Random(42), trace_states=True,
            duola_rules=applied.get("duola_rules", "june_2026"),
            target_rule=applied.get("target_rule", "front_row"), hero_skills=bundle.hero_skills)
        log = engine.run()
    expected, actual = official_actions(bundle.raw_br), simulated_actions(log)
    row = dict(index=index, mode=mode, diagnostic_only=mode != "baseline",
               suppressed_300=suppressed, settled_tali_guard_rate=settled_guard,
               resist165_probe=resist, official_winner=bundle.winner, engine_winner=log.winner,
               official_actions=len(expected), engine_actions=len(actual),
               first_divergence=first_divergence(expected, actual),
               first_structural_divergence=first_structure(expected, actual),
               first_structural_divergence_from_action5=first_structure(expected, actual, 4),
               official_sequence=sequence(expected), engine_sequence=sequence(actual),
               ji_hits=ji_hits, official_trace=expected, engine_trace=actual,
               auxiliary_events=[s for s in log.events if s.startswith("龙尊附伤实验")])
    print(json.dumps({k: row[k] for k in (
        "index", "mode", "engine_actions", "first_structural_divergence_from_action5")},
        ensure_ascii=False), flush=True)
    return row


def contract_evidence():
    evidence = []
    for number, index, uid in ((26, 4, 3375), (26, 7, 3375),
                               (10, 4, 1653), (13, 1, 1653)):
        bundle = load_battle_from_replay(str(ROOT.parent / f"战斗回放{number}.json"), index)
        records = []
        for frame_index, frame in enumerate(bundle.raw_br.get("fr", [])):
            for record_index, record in enumerate(frame.get("rl", [])):
                if record.get("cci") != uid or str(record.get("si")) not in (
                        "207532", "206874", "106874"):
                    continue
                actor = record.get("cn") or {}
                records.append({"frame": frame_index, "record": record_index,
                                "actor_uid": uid, "skill": record.get("si"),
                                "pr": record.get("pr"), "fbs": record.get("fbs"),
                                "hp": actor.get("ahp"), "vigour": actor.get("avg"),
                                "att_vgs": actor.get("att_vgs"),
                                "bb_vgs": actor.get("bb_vgs"),
                                "form_changes": actor.get("rl")})
        evidence.append({"replay": number, "report_index": index, "records": records})
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Create a new audit JSON; never overwrite one.")
    args = parser.parse_args()
    if args.out and args.out.exists():
        parser.error("output exists; choose another path to preserve previous audit evidence")
    observed = [ROOT.parent / f"战斗回放{number}.json" for number in (10, 13, 17, 19, 21, 26, 27)]
    observed += [PROFILE] + SOURCE_PATHS
    before = hashes(observed)
    rows = [run(index, *mode) for index in (4, 7) for mode in MODES]
    forms = contract_evidence()
    after = hashes(observed)
    assert before == after, "probe unexpectedly modified source, replay, or profile"
    result = {"purpose": "Causal diagnosis only; action count equality is insufficient",
              "profile": str(PROFILE), "seed": 42, "inputs_unchanged": True,
              "sha256": before, "runs": rows, "contract_form_evidence": forms}
    if args.out:
        with args.out.open("x", encoding="utf-8") as output:
            json.dump(result, output, ensure_ascii=False, indent=2)
        print("AUDIT", str(args.out.resolve()))
    print("INPUTS_UNCHANGED", before == after)


if __name__ == "__main__":
    main()
