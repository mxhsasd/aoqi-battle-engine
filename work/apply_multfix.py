# -*- coding: utf-8 -*-
import json,statistics,collections,shutil,os
b=r"F:\奥奇传说\aoqi-battle-engine"
# 1) 计算每技能首差比 -> mult_fix.json
D=json.load(open(b+r"\work\replay_compare_all.json",encoding="utf-8"))
def firsthp(r):
    ot=r.get("official_trace") or []; et=r.get("engine_trace") or []
    for i in range(min(len(ot),len(et))):
        for x,y in zip(ot[i].get("targets",[]),et[i].get("targets",[])):
            if x.get("hp_damage")!=y.get("hp_damage") and x.get("hp_damage") and y.get("hp_damage"):
                return x,y,et[i]
    return None,None,None
bs=collections.defaultdict(list)
for r in D["results"]:
    x,y,ea=firsthp(r)
    if x is None or float(y["hp_damage"])==0: continue
    bs[str(ea.get("skill_id"))].append(float(x["hp_damage"])/float(y["hp_damage"]))
fix={}
for s,v in bs.items():
    if len(v)>=8:
        rt=statistics.median(v)
        if abs(rt-1)>=0.05:
            fix[s]=round(rt,4)
json.dump(fix,open(b+r"\work\mult_fix.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
print("mult_fix 技能数:",len(fix))
print(fix)
# 2) 打补丁 runner.py
f=b+r"\engine\runner.py"
bak=f+".bak_multfix"
if not os.path.exists(bak): shutil.copy(f,bak)
t=open(f,encoding="utf-8").read()
if "_MULT_FIX" in t:
    print("补丁已存在")
else:
    anchor="from __future__ import annotations"
    block=anchor+"\nimport os as _os, json as _json\n_MULT_FIX = {}\n_p = _os.environ.get('AQ_MULT_FIX')\nif _p and _os.path.exists(_p):\n    try:\n        _MULT_FIX = {str(k): float(v) for k, v in _json.load(open(_p, encoding='utf-8')).items()}\n    except Exception:\n        _MULT_FIX = {}"
    if anchor in t:
        t=t.replace(anchor,block,1)
    else:
        t=block+"\n"+t
    pm="            per_mult = max(target_mult, attack_floor) if attack_floor is not None else target_mult"
    assert pm in t,"per_mult anchor not found"
    add=pm+"\n            if _MULT_FIX:\n                _si2 = None\n                try:\n                    _si2 = str(self._cast_skill_id(unit, is_super))\n                except Exception:\n                    _si2 = None\n                if _si2 in _MULT_FIX:\n                    per_mult = per_mult * _MULT_FIX[_si2]"
    t=t.replace(pm,add,1)
    open(f,"w",encoding="utf-8").write(t)
    print("runner.py 补丁完成")
