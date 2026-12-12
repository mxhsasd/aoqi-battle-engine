# -*- coding: utf-8 -*-
import json
D=json.load(open(r"F:\奥奇传说\aoqi-battle-engine\work\replay_compare_all.json",encoding="utf-8"))
res=D["results"]
# 找一个有 hp_damage 首差的场次
def firsthp(r):
    ot=r.get("official_trace") or []; et=r.get("engine_trace") or []
    for i in range(min(len(ot),len(et))):
        for x,y in zip(ot[i].get("targets",[]),et[i].get("targets",[])):
            if x.get("hp_damage")!=y.get("hp_damage"):
                return i,ot[i],et[i],x,y
    return None,None,None,None,None
r=res[0]
print("result keys:",list(r.keys()))
i,oa,ea,ox,oy=firsthp(r)
if oa is None:
    for rr in res:
        i,oa,ea,ox,oy=firsthp(rr); 
        if oa is not None: r=rr; break
print("\n== 首差 action 下标:",i)
print("official action keys:",list(oa.keys()))
print("official action(非targets):",{k:v for k,v in oa.items() if k!='targets'})
print("engine action(非targets):",{k:v for k,v in ea.items() if k!='targets'})
print("\nofficial target:",json.dumps(ox,ensure_ascii=False)[:600])
print("\nengine target:",json.dumps(oy,ensure_ascii=False)[:600])
print("\nresult 非trace键:",{k:r[k] for k in r if k not in ('official_trace','engine_trace')})
