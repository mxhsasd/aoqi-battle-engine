"""临时排查：全部战报里 7532 极 的官方出手目标与敌阵战斗力排序。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engine.config import data_path
from engine.data_loader import extract_reports, load_battle_from_replay
from engine.replay_compare import official_actions

RID = int(sys.argv[1]) if len(sys.argv) > 1 else 7532
seen = set()
for p in sorted(data_path('replay_dir', 'data/replays').glob('*.txt')):
    b = load_battle_from_replay(str(p), 0)
    units = {f"{u.team_id}:{u.uid}": u for u in b.team0_units + b.team1_units}
    acts = official_actions(b.raw_br)
    for a in acts[:12]:
        u = units.get(f"{a['actor'][0]}:{a['actor'][1]}")
        if not u or u.race_id != RID or not a['targets']:
            continue
        enemy = [v for v in units.values() if v.team_id != u.team_id]
        rank = sorted(enemy, key=lambda e: -e.fight_power)[:4]
        sig = (tuple(sorted((e.uid, e.name) for e in enemy)), a['targets'][0]['key'])
        if sig in seen:
            continue
        seen.add(sig)
        t = units[a['targets'][0]['key']]
        print(p.name, 'round', a['round'], 'super', a['is_super'], '->', t.uid, t.name, t.fight_power,
              '| top:', [(e.uid, e.name.split(']')[-1], e.fight_power) for e in rank])
        break
