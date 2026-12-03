"""Re-run Noah and replay outcome checks after the recovery-trigger fix."""
from __future__ import annotations

import copy
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data_loader import load_battle_from_replay
from engine.runner import BattleEngine

DATA_ROOT = ROOT.parent


def simulate(path: Path, index: int, seed: int = 42) -> dict:
    battle = load_battle_from_replay(str(path), report_index=index)
    engine = BattleEngine(
        copy.deepcopy(battle.team0_units),
        copy.deepcopy(battle.team1_units),
        copy.deepcopy(battle.soul0),
        copy.deepcopy(battle.soul1),
        team0_speed=battle.team0_speed,
        team1_speed=battle.team1_speed,
        challenge=copy.deepcopy(battle.challenge),
        hero_skills=dict(battle.hero_skills),
        rng=random.Random(seed),
    )
    result = engine.run()
    return {
        "file": path.name,
        "report_index": index,
        "official_winner": battle.winner,
        "simulated_winner": result.winner,
        "winner_matches": battle.winner == result.winner,
        "steps": len(engine.log.steps),
        "team0_actions": [
            {"name": step.actor_name, "uid": step.actor_uid, "super": step.is_super}
            for step in engine.log.steps if step.team_id == 0
        ],
        "noah_recovery_triggers": [
            event for event in engine.log.events if "回血/枷锁连携" in event
        ],
    }


def main() -> None:
    groups: dict[str, list[dict]] = {}
    for number in (None, 2, 3):
        filename = f"战斗回放{number if number is not None else ''}.json"
        path = DATA_ROOT / filename
        battle = load_battle_from_replay(str(path), report_index=0)
        # Replay0 is included among the challenge regression fixtures; retain
        # all records in the source files rather than assuming a fixed count.
        from engine.data_loader import extract_reports
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        count = len(extract_reports(raw))
        groups[filename] = [simulate(path, index) for index in range(count)]

    pvp: dict[str, list[dict]] = {}
    for number in range(4, 8):
        path = DATA_ROOT / f"战斗回放{number}.json"
        pvp[path.name] = [simulate(path, 0)]

    later: dict[str, list[dict]] = {}
    for number in (13, 14):
        path = DATA_ROOT / f"战斗回放{number}.json"
        from engine.data_loader import extract_reports
        count = len(extract_reports(json.loads(path.read_text(encoding="utf-8-sig"))))
        later[path.name] = [simulate(path, i) for i in range(count)]

    target_path = DATA_ROOT / "战斗回放3.json"
    target = [simulate(target_path, 1, seed) for seed in range(200, 300)]
    groups_summary = {
        name: {"reports": len(rows), "matches": sum(row["winner_matches"] for row in rows)}
        for name, rows in groups.items()
    }
    pvp_summary = {
        name: {"reports": len(rows), "matches": sum(row["winner_matches"] for row in rows)}
        for name, rows in pvp.items()
    }
    later_summary = {
        name: {"reports": len(rows), "matches": sum(row["winner_matches"] for row in rows)}
        for name, rows in later.items()
    }
    output = {
        "challenge_replays": groups_summary,
        "challenge_total": {
            "reports": sum(len(rows) for rows in groups.values()),
            "matches": sum(row["winner_matches"] for rows in groups.values() for row in rows),
        },
        "ordinary_pvp": pvp_summary,
        "ordinary_pvp_total": {
            "reports": sum(len(rows) for rows in pvp.values()),
            "matches": sum(row["winner_matches"] for rows in pvp.values() for row in rows),
        },
        "replays_13_14": later_summary,
        "target_replay3_report1": {
            "seeds": [200, 300],
            "wins": sum(row["simulated_winner"] == 0 for row in target),
            "battles": len(target),
            "win_rate": sum(row["simulated_winner"] == 0 for row in target) / len(target),
            "seed200": target[0],
        },
        "details": {
            "challenge": groups,
            "ordinary_pvp": pvp,
            "replays_13_14": later,
            "target_replay3_report1": target,
        },
    }
    out_path = ROOT / "work" / "nuoya_regression.json"
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in output.items() if key != "details"},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
