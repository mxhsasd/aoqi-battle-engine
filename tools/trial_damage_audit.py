"""Read-only first-exchange audit. Forced outcomes are diagnostics, not predictions."""
import argparse
import copy
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from engine.data_loader import load_battle_from_replay
from engine.profiles import apply_profile
from engine.runner import BattleEngine
from engine.skills.registry import get_handler_for_unit,resolve_attack_type
from engine.models import check_attr_relation
from engine.damage import strike


def audit(path,profile):
    bundle=load_battle_from_replay(path)
    if len(bundle.team0_units)!=1 or len(bundle.team1_units)!=1:
        raise ValueError('此诊断仅支持双方各1只精灵；不适用于多目标或召唤阵容')
    selected=apply_profile(bundle,profile)
    engine=BattleEngine(bundle.team0_units,bundle.team1_units,duola_rules=selected.get('duola_rules','bwiki'))
    engine._phase_battle_enter();engine._phase_big_round_start(1)
    roster={(u.team_id,u.uid):u for side in engine.sides.values() for u in side.units}
    rows=[];seen=set()
    for frame in bundle.raw_br['fr']:
        for act in frame.get('rl',[]):
            if act.get('orrt',1)!=1 or 'cci' not in act:continue
            key=(act['cti'],act['cci'])
            if key in seen:continue
            seen.add(key)
            if act.get('csn')!=1:continue
            attacker=roster.get(key)
            if attacker is None:continue
            super_id=attacker.skill_ids.get('super');normal_id=attacker.skill_ids.get('normal')
            if act['si'] not in (super_id,normal_id):continue
            is_super=act['si']==super_id
            targets=[t for t in act.get('trl',[]) if 'att_hps' in (t.get('tn') or {})]
            spec=get_handler_for_unit(attacker.race_id,attacker.name).get_skill_spec(engine,attacker,is_super)
            for t in targets:
                target=roster.get((t['tti'],t['tci']))
                if target is None:continue
                a,d=copy.deepcopy(attacker),copy.deepcopy(target)
                mult=spec.mult_pct/(len(targets) if spec.total_share else 1)
                counter,weak=check_attr_relation(a.attr,d.attr)
                hit=strike(a,d,mult,kind=spec.kind,segments=spec.segments,attack_type=spec.attack_type or resolve_attack_type(a,is_super),
                           is_super=is_super,vigour_used=attacker.vigour if is_super else 100,
                           countered=counter,weak=weak,force_crit=bool(t.get('iscr')),force_block=bool(t.get('isbl')),
                           force_dodge=not bool(t.get('ishit')),instant_kill_flat=spec.instant_kill_flat)
                observed=-sum(float(x) for x in str(t['tn']['att_hps']).split(',') if x)
                rows.append({'actor':key,'target':(t['tti'],t['tci']),'skill':act['si'],
                             'observed_damage':observed,'controlled_damage':hit.to_hp,'difference':hit.to_hp-observed,
                             'crit':hit.is_crit,'block':hit.is_block,'hit':not hit.dodged,
                             'multiplier':mult,'attacker_vigour':attacker.vigour,
                             'attack_defense':a.effective_atk_and_def(d,spec.attack_type or resolve_attack_type(a,is_super)),
                             'log':hit.log})
    return {'mode':'diagnostic_first_exchange_forced_observed_flags',
            'limitations':'Uses battle-entry state for each actor. Does not replay prior damage, status, shields or after-cast hooks. Intended only for this single-unit first exchange; not full replay fidelity.',
            'profile':selected,'rows':rows}

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('replay');ap.add_argument('--profile',required=True,type=Path);ap.add_argument('--out',required=True,type=Path)
    args=ap.parse_args();result=audit(args.replay,json.loads(args.profile.read_text(encoding='utf-8-sig')))
    args.out.parent.mkdir(parents=True,exist_ok=True);args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    for r in result['rows']:print(r['actor'],'->',r['target'],'actual',r['observed_damage'],'controlled',r['controlled_damage'],'diff',r['difference'])
