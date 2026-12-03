"""Read-only source-replay audit; results are written only to an explicit work file."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data_loader import extract_reports, load_battle_from_replay
from engine.replay_compare import official_actions, simulated_actions
from engine.runner import BattleEngine


def source_hashes():
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(ROOT.parent.glob('战斗回放*.json'))}


def audit_report(path, index, seed):
    bundle = load_battle_from_replay(str(path), index)
    elite = next((u for u in bundle.team1_units
                  if u.is_elite or (bundle.challenge and
                                   u.uid == bundle.challenge.elite_uid)), None)
    official_hp = elite.hp if elite else None
    if elite:
        for frame in bundle.raw_br.get('fr', []):
            for record in frame.get('rl', []):
                if record.get('cti') == 1 and record.get('cci') == elite.uid:
                    official_hp = record.get('cn', {}).get('ahp', official_hp)
                for target in record.get('trl', []):
                    if target.get('tti') == 1 and target.get('tci') == elite.uid:
                        official_hp = (target.get('tn') or {}).get('ahp', official_hp)
    engine = BattleEngine(bundle.team0_units, bundle.team1_units, bundle.soul0, bundle.soul1,
                          team0_speed=bundle.team0_speed, team1_speed=bundle.team1_speed,
                          challenge=bundle.challenge, hero_skills=bundle.hero_skills,
                          rng=random.Random(seed), trace_states=True)
    log = engine.run()
    result = dict(file=path.name, index=index, seed=seed,
                  official_winner=bundle.winner, engine_winner=log.winner,
                  winner_matches=bundle.winner == log.winner,
                  official_elite_hp=official_hp, engine_elite_hp=elite.hp if elite else None,
                  official_actions=len(official_actions(bundle.raw_br)),
                  engine_actions=sum(bool(s.hits) for s in log.steps))
    if path.name == '战斗回放15.json':
        result.update(official_trace=official_actions(bundle.raw_br),
                      engine_trace=simulated_actions(log), events=log.events)
    return result


def run_tests(log_path):
    suite = unittest.defaultTestLoader.discover(str(ROOT / 'tests'))
    selected, excluded = [], []

    def collect(node):
        if isinstance(node, unittest.TestSuite):
            for child in node:
                collect(child)
        elif node.id().endswith('.test_64_replay23_max_fp_priority'):
            excluded.append(node.id())
        else:
            selected.append(node)

    collect(suite)
    with log_path.open('w', encoding='utf-8') as stream:
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.TestSuite(selected))
    return dict(run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                skipped=len(result.skipped), excluded=excluded,
                failure_ids=[t.id() for t, _ in result.failures],
                error_ids=[t.id() for t, _ in result.errors], log=str(log_path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--tests', action='store_true')
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    hashes = source_hashes()
    rows = []
    for suffix in ('', '1', '2', '3', '15'):
        path = ROOT.parent / f'战斗回放{suffix}.json'
        count = len(extract_reports(json.loads(path.read_text(encoding='utf-8-sig'))))
        group = [audit_report(path, i, args.seed) for i in range(count)]
        rows.extend(group)
        print(path.name, f'{sum(r["winner_matches"] for r in group)}/{count}', flush=True)
    summary = {}
    for row in rows:
        group = summary.setdefault(row['file'], dict(reports=0, matches=0))
        group['reports'] += 1
        group['matches'] += row['winner_matches']
    output = dict(seed=args.seed, summary=summary, rows=rows, source_hashes_before=hashes)
    if args.tests:
        output['tests'] = run_tests(args.output.with_suffix('.unittest.log'))
        print('tests', json.dumps(output['tests'], ensure_ascii=False), flush=True)
    output['source_hashes_after'] = source_hashes()
    output['source_replays_unchanged'] = hashes == output['source_hashes_after']
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
    print('saved', str(args.output), flush=True)


if __name__ == '__main__':
    main()
