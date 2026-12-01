"""临时排查：打印双方阵容与前 N 个官方/引擎行动。用法: python -B work/cmp/peek.py <战报名> [N]"""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engine.config import data_path
from engine.data_loader import load_battle_from_replay
from engine.replay_compare import official_actions, simulated_actions
from engine.runner import BattleEngine

name = sys.argv[1]
n = int(sys.argv[2]) if len(sys.argv) > 2 else 6
p = Path(name) if Path(name).exists() else data_path('replay_dir', 'data/replays') / name
b = load_battle_from_replay(str(p), 0)
print('hero_skills', b.hero_skills)
for u in b.team0_units + b.team1_units:
    print(f"T{u.team_id} uid={u.uid} rid={u.race_id} {u.name} pos=({u.x},{u.y}) attr={u.attr} role={u.base_role()} fp={u.fight_power} hp={u.hp_max} contract={u.is_contract}")
eng = BattleEngine(b.team0_units, b.team1_units, b.soul0, b.soul1, team0_speed=b.team0_speed,
                   team1_speed=b.team1_speed, challenge=b.challenge, rng=random.Random(42),
                   trace_states=True, hero_skills=b.hero_skills)
log = eng.run()
off, sim = official_actions(b.raw_br), simulated_actions(log)
for i in range(n):
    a = off[i] if i < len(off) else None
    s = sim[i] if i < len(sim) else None
    if a:
        print('OFF', i + 1, a['round'], a['actor'], a['is_super'], [(t['key'], t['hp_damage'], t['shield_damage']) for t in a['targets']])
    if s:
        print('ENG', i + 1, s['round'], s['actor'], s['is_super'], [(t['key'], t['hp_damage'], t['shield_damage']) for t in s['targets']])
