"""Fixed endpoint cross-check; badge placement remains a hypothesis."""
import json,sys,argparse
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from engine.data_loader import load_battle_from_replay
from engine.replay_compare import compare_bundle

def run(replay):
 rows=[]
 for mode in ('off','body','total'):
  for boost in (.12,.30):
   p={'label':f'全灵初元魂独立乘区候选{mode}，弑戮固定边界{boost}; 不模拟服务器随机值','stats_source':'swf_lingchu_set3','duola_rules':'local_legacy',
      'star_experiment':{'shilu_fixed':boost,'guard_mode':'settled_before_shield'},'badge_experiment':mode}
   r=compare_bundle(load_battle_from_replay(replay),profile=p)
   rows.append({'mode':mode,'boost':boost,'report':r})
 return rows
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('replay');ap.add_argument('--out',type=Path,required=True);args=ap.parse_args()
 rows=run(args.replay);args.out.parent.mkdir(parents=True,exist_ok=True);args.out.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
 for r in rows:
  hits=[(a['actor'], t) for a in r['report']['engine_trace'] if a['actor'][0]==0 for t in a['targets']]
  print(r['mode'],r['boost'],[(actor, t['key'], t['hp_damage'], t['shield_damage']) for actor,t in hits])
