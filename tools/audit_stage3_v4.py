"""Reproducible outcome regression and stage-three block observations."""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine.data_loader import extract_reports, load_battle_from_replay
from engine.runner import BattleEngine
from engine.replay_compare import official_actions


def main():
    rows, observations = [], []
    for number in [None, 1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12]:
        path = ROOT.parent / f"战斗回放{number if number else ''}.json"
        reports = extract_reports(json.loads(path.read_text(encoding='utf-8-sig')))
        for index, report in enumerate(reports):
            b = load_battle_from_replay(str(path), index)
            engine = BattleEngine(b.team0_units, b.team1_units, b.soul0, b.soul1,
                                  team0_speed=b.team0_speed, team1_speed=b.team1_speed,
                                  challenge=b.challenge, hero_skills=b.hero_skills,
                                  rng=random.Random(42))
            result = engine.run()
            rows.append(dict(file=path.name, index=index, official=b.winner,
                             simulated=result.winner, match=b.winner == result.winner))
            if number in (9, 10):
                small = {str(u.uid) for u in b.team0_units if u.race_id == 7573}
                for ai, action in enumerate(official_actions(report)[:3], 1):
                    if action['actor'] != [1, 1]:
                        continue
                    for target in action['targets']:
                        if target['key'].split(':')[-1] in small:
                            observations.append(dict(file=path.name, index=index, action=ai, **target))
    summary = {}
    for row in rows:
        entry = summary.setdefault(row['file'], dict(reports=0, matches=0))
        entry['reports'] += 1
        entry['matches'] += row['match']
    output = dict(seed=42, summary=summary, rows=rows, second_action_small_luyin=observations)
    out = ROOT / 'work' / (sys.argv[1] if len(sys.argv) > 1 else 'stage3_v4_regression.json')
    out.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    print('block observations:', len(observations), 'blocked:', sum(bool(o['block']) for o in observations), flush=True)


if __name__ == '__main__':
    main()
