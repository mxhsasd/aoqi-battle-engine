"""Read-only replay experiments; writes only this audit directory's JSON output."""
import copy
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from engine.data_loader import load_battle_from_replay
from engine.profiles import apply_profile
from engine.replay_compare import compare_bundle, first_divergence, official_actions, simulated_actions
from engine.runner import BattleEngine

OUT = Path(__file__).resolve().parent
BASELINE = json.loads((OUT / 'default_before.json').read_text(encoding='utf-8'))
SWF = json.loads((ROOT / 'data/profiles/all_lingchu_swf.json').read_text(encoding='utf-8'))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def total(rows):
    return dict(reports=len(rows), winner_matches=sum(r['winner_matches'] for r in rows),
                official_actions=sum(r['official_actions'] for r in rows),
                engine_actions=sum(r['engine_actions'] for r in rows),
                exact_traces=sum(r['first_divergence'] is None for r in rows))


def compact(r):
    return {k: r[k] for k in ('path', 'report_index', 'official_winner', 'engine_winner',
                              'winner_matches', 'official_actions', 'engine_actions', 'first_divergence')}


def run_focus(index, profile):
    path = ROOT.parent / '战斗回放26.json'
    b = load_battle_from_replay(str(path), index)
    p = apply_profile(b, profile)
    e = BattleEngine(b.team0_units, b.team1_units, b.soul0, b.soul1,
                     team0_speed=b.team0_speed, team1_speed=b.team1_speed,
                     challenge=b.challenge, rng=random.Random(42), trace_states=True,
                     duola_rules=p.get('duola_rules', 'june_2026'),
                     target_rule=p.get('target_rule', 'front_row'), hero_skills=b.hero_skills)
    log = e.run()
    expected, actual = official_actions(b.raw_br), simulated_actions(log)
    def short(a):
        return dict(actor=a['actor'], skill=a['skill_id'], targets=a['targets'],
                    mob_hp=a['state_after'].get('1:3400', {}).get('hp'),
                    hanged_hp=a['state_after'].get('1:3404', {}).get('hp'))
    return dict(profile=p, official_winner=b.winner, engine_winner=log.winner,
                official_actions=len(expected), engine_actions=len(actual),
                first_divergence=first_divergence(expected, actual),
                official_trace=[short(a) for a in expected],
                engine_trace=[short(a) for a in actual],
                auxiliary_events=[s for s in log.events if s.startswith('龙尊附伤实验')])


def main():
    off, on, unchanged_errors, changes, flips = [], [], [], [], []
    for before in BASELINE['results']:
        path, index = before['path'], before['report_index']
        after = compare_bundle(load_battle_from_replay(path, index))
        after['report_index'] = index
        off.append(after)
        if after != before:
            unchanged_errors.append(dict(path=path, index=index,
                                         differing_fields=[k for k in before if before[k] != after.get(k)]))
        profile = {'label': '7238附伤文案实验；缓存面板', 'longzun_aux_experiment': True}
        experiment = compare_bundle(load_battle_from_replay(path, index), profile=profile)
        experiment['report_index'] = index
        on.append(experiment)
        if experiment['engine_trace'] != after['engine_trace']:
            changes.append(dict(path=path, index=index, off=compact(after), on=compact(experiment),
                                off_trace_sha256=digest(after['engine_trace']),
                                on_trace_sha256=digest(experiment['engine_trace'])))
        if experiment['engine_winner'] != after['engine_winner']:
            flips.append(dict(path=path, index=index, official=after['official_winner'],
                              off=after['engine_winner'], on=experiment['engine_winner']))
    result = dict(default_off=total(off), cache_on=total(on),
                  default_changed=unchanged_errors, changed_cases=changes, winner_flips=flips)
    print('CORPUS', json.dumps({k: result[k] for k in ('default_off', 'cache_on', 'default_changed', 'winner_flips')}, ensure_ascii=False), flush=True)
    assert not unchanged_errors, unchanged_errors
    focused = []
    for index in range(8):
        for guard, resist in ((False, False), (False, True), (True, False), (True, True)):
            if index not in (4, 7) and (guard or resist):
                continue
            profile = copy.deepcopy(SWF)
            if guard:
                b = load_battle_from_replay(str(ROOT.parent / '战斗回放26.json'), index)
                excluded = [f'{u.team_id}:{u.uid}' for u in b.team0_units + b.team1_units]
                profile['star_experiment'] = {'shilu_fixed': 0.12, 'guard_mode': 'pre_shield',
                                              'shilu_excluded_units': excluded}
            if resist:
                profile['resist_overrides'] = {'1:3404': 165}
            pair = dict(index=index, guard_only_diagnostic=guard, resist165_diagnostic=resist)
            for enabled in (False, True):
                p = copy.deepcopy(profile)
                p['longzun_aux_experiment'] = enabled
                p['label'] += f'; aux={enabled}; guard_only={guard}; resist165={resist}'
                pair['on' if enabled else 'off'] = run_focus(index, p)
            focused.append(pair)
            on_row, off_row = pair['on'], pair['off']
            print('FOCUS', index, 'guard', guard, 'resist165', resist,
                  'actions', off_row['engine_actions'], '->', on_row['engine_actions'],
                  'official', on_row['official_actions'], 'winner', on_row['engine_winner'],
                  'mob_first4', [a['mob_hp'] for a in on_row['engine_trace'][:4]],
                  'actor5', (on_row['engine_trace'][4]['actor'] if len(on_row['engine_trace']) > 4 else None), flush=True)
    result['focus'] = focused
    openings = []
    for number, count in ((17, 5), (27, 4)):
        for index in range(count):
            p = dict(SWF, longzun_aux_experiment=True)
            row = compare_bundle(load_battle_from_replay(str(ROOT.parent / f'战斗回放{number}.json'), index), profile=p)
            damage = row['engine_trace'][0]['targets'][0]['hp_damage']
            assert damage == 1302437, (number, index, damage)
            openings.append(dict(replay=number, index=index, damage=damage))
    result['opening_checks'] = openings
    result['raw_sha256'] = {str(ROOT.parent / f'战斗回放{n}.json'):
                            hashlib.sha256((ROOT.parent / f'战斗回放{n}.json').read_bytes()).hexdigest()
                            for n in (17, 19, 21, 26, 27)}
    (OUT / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print('OPENINGS', len(openings), 'all 1302437', flush=True)
    print('RESULT', str(OUT / 'result.json'), flush=True)


if __name__ == '__main__':
    main()
