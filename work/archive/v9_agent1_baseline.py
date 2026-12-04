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
from tools import solve_stage3_targeted as base

REPLAY = ROOT.parent / "战斗回放3.json"
LINEUP = [
    ("万始归终·极", (0, 2)),
    ("万灵神冕·究", (0, 0)),
    ("天鹰守域·阿瑞斯", (0, 1)),
    ("断界终湮·路因加德", (1, 1)),
    ("恒规秩序·龙尊", (1, 2)),
    ("造赋王者·以撒", (1, 0)),
    ("时朔天神·诺亚", (2, 1)),
]
SEEDS = range(400, 500)


def main() -> None:
    db = base.load_real_pet_stats()
    pets = db["pets"]
    race_map = base.resolve_real_race_map(db)
    contracts = json.loads((ROOT / "data/bwiki_summon_contracts.json").read_text(
        encoding="utf-8"
    ))["lingchu_contracts"]
    replay = load_battle_from_replay(str(REPLAY), report_index=0)
    assert base.is_targeted_valid(LINEUP, pets, contracts)
    assert base.hero_skill_options(LINEUP, pets) == [(307616, "天鹰守域·阿瑞斯")]
    battles = []
    roster = []
    seed400_trace = None
    for seed in SEEDS:
        team0, soul0, companion = base.build_player_team(LINEUP, pets, race_map)
        if seed == SEEDS.start:
            roster = [
                {
                    "uid": u.uid, "race_id": u.race_id, "name": u.name,
                    "position": [u.x, u.y], "contract": u.is_contract,
                    "envoy": u.is_envoy, "envoy_owner_uid": u.envoy_owner_uid,
                    "companion": companion is not None and u.uid == companion["uid"],
                    "stats_source": "data/pet_stats_lingchu169.json",
                    "stats_real_account": "stats_real_account" in u.flags,
                    "stats_missing": "stats_missing" in u.flags,
                    "hp": u.hp, "atk": u.atk, "speed": u.speed,
                }
                for u in team0
            ]
        team1 = copy.deepcopy(replay.team1_units)
        skills = {1: replay.hero_skills[1]} if 1 in replay.hero_skills else {}
        skills[0] = 307616
        engine = BattleEngine(
            team0, team1, copy.deepcopy(soul0), copy.deepcopy(replay.soul1),
            team0_speed=base.lineup_speed(LINEUP, pets),
            team1_speed=replay.team1_speed, challenge=copy.deepcopy(replay.challenge),
            hero_skills=skills, rng=random.Random(seed),
        )
        result = engine.run()
        elite = next(u for u in engine.sides[1].units if u.uid == 1)
        if seed == SEEDS.start:
            seed400_trace = {
                "winner": result.winner,
                "big_rounds": result.big_rounds_played,
                "elite_hp": elite.hp,
                "last_player_alive": [
                    {"uid": u.uid, "race_id": u.race_id, "name": u.name, "hp": u.hp}
                    for u in engine.sides[0].units if u.alive
                ],
                "actions": [
                    {
                        "team": step.team_id, "uid": step.actor_uid,
                        "race_id": step.actor_race_id, "name": step.actor_name,
                        "targets": [
                            {"uid": h.target_uid, "mult_pct": h.mult_pct,
                             "hp_damage": h.to_hp, "block": h.is_block,
                             "critical": h.is_crit}
                            for h in step.hits
                        ],
                    }
                    for step in result.steps
                ],
                "events": result.events,
            }
        battles.append({
            "seed": seed,
            "winner": result.winner,
            "win": result.winner == 0,
            "elite_hp": max(0, elite.hp),
            "big_rounds": result.big_rounds_played,
            "player_alive": len(engine.sides[0].alive_units()),
        })
    losses = [b for b in battles if not b["win"]]
    output = {
        "version": "v9_agent1_baseline",
        "lineup": [{"name": n, "position": list(p), "contract": i == 6}
                   for i, (n, p) in enumerate(LINEUP)],
        "hero_skill_id": 307616,
        "hero_skill_owner": "天鹰守域·阿瑞斯",
        "seed_range": [400, 499],
        "stats_file": str(ROOT / "data/pet_stats_lingchu169.json"),
        "stats_sha256": __import__("hashlib").sha256(
            (ROOT / "data/pet_stats_lingchu169.json").read_bytes()
        ).hexdigest(),
        "roster_with_auto_units": roster,
        "auto_units": [
            {k: v for k, v in u.items() if k in
             ("uid", "race_id", "name", "position", "contract", "envoy",
              "envoy_owner_uid", "companion")}
            for u in roster if u["contract"] or u["envoy"] or u["companion"] or u["race_id"] == 7356
        ],
        "summary": {
            "wins": sum(b["win"] for b in battles),
            "battles": len(battles),
            "win_rate": sum(b["win"] for b in battles) / len(battles),
            "losses": len(losses),
            "loss_elite_hp_mean": (sum(b["elite_hp"] for b in losses) / len(losses)
                                   if losses else None),
            "all_battle_elite_hp_mean": sum(b["elite_hp"] for b in battles) / len(battles),
        },
        "seed400_trace": seed400_trace,
        "battles": battles,
    }
    destination = ROOT / "work/v9_agent1_baseline.json"
    destination.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(output["summary"], ensure_ascii=False))
    print("auto_units", json.dumps(output["auto_units"], ensure_ascii=False))
    print("saved", destination)


if __name__ == "__main__":
    main()
