"""Compare fixed effect endpoints; does not fit random rolls to observed damage."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from engine.data_loader import load_battle_from_replay
from engine.replay_compare import compare_bundle

def run(path):
    result=[]
    for mode in ('off','hp_only','pre_shield','settled_before_shield'):
        for boost in ((None,) if mode=='off' else (.12,.30)):
            profile={'label':f'固定边界实验 {mode}, 弑戮={boost}; 不代表服务器随机抽样','duola_rules':'local_legacy','stats_source':'swf_trial_set3'}
            if boost is not None:profile['star_experiment']={'shilu_fixed':boost,'guard_mode':mode}
            r=compare_bundle(load_battle_from_replay(path),profile=profile)
            comparisons=[]
            for idx,(a,b) in enumerate(zip(r['official_trace'],r['engine_trace']),1):
                if a['actor']!=b['actor'] or [t['key'] for t in a['targets']]!=[t['key'] for t in b['targets']]:break
                for t,h in zip(a['targets'],b['targets']):
                    comparisons.append({'action':idx,'actor':a['actor'],'target':t['key'],'observed_hp':t['hp_damage'],
                                        'simulated_hp':h['hp_damage'],'observed_shield':t.get('shield_damage'),
                                        'simulated_shield':h.get('shield_damage'),'effects':h.get('effect_log')})
            result.append({'mode':mode,'shilu_fixed':boost,'comparison':comparisons,'report':r})
    return result

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('replay');ap.add_argument('--out',required=True,type=Path)
    args=ap.parse_args();rows=run(args.replay);args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    for r in rows:
        print(r['mode'],r['shilu_fixed'],'actions',r['report']['engine_actions'])
        for c in r['comparison']:
            if c['actor'][0]==0:print(' action',c['action'],'HP',c['observed_hp'],c['simulated_hp'],'shield',c['observed_shield'],c['simulated_shield'])
