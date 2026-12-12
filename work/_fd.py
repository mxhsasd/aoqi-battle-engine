# -*- coding: utf-8 -*-
import json,collections
D=json.load(open(r"F:\奥奇传说\aoqi-battle-engine\work\replay_compare_after.json",encoding="utf-8"))
res=D["results"]
def firstdiv(r):
    ot=r.get("official_trace") or []; et=r.get("engine_trace") or []
    for i in range(min(len(ot),len(et))):
        eo=ot[i].get("targets",[]); ee=et[i].get("targets",[])
        if len(eo)!=len(ee): return i,"targets"
        for x,y in zip(eo,ee):
            if x.get("hp_damage")!=y.get("hp_damage"): return i,"hp_damage"
            if bool(x.get("crit"))!=bool(y.get("crit")): return i,"crit"
            if bool(x.get("block"))!=bool(y.get("block")): return i,"block"
    return None,"none"
fc=collections.Counter(); fld=collections.Counter(); u1667=collections.Counter()
for r in res:
    i,f=firstdiv(r); fld[f]+=1
    # 找首个含1667的block差异
    ot=r.get("official_trace") or []; et=r.get("engine_trace") or []
    found=False
    for k in range(min(len(ot),len(et))):
        for x,y in zip(ot[k].get("targets",[]),et[k].get("targets",[])):
            if "1667" in str(y.get("uid","")) or "1667" in str(x.get("uid","")):
                if bool(x.get("block"))!=bool(y.get("block")): u1667["1667block_diff"]+=1; found=True; break
        if found: break
print("场次",len(res))
print("首差字段分布:",dict(fld))
print("含raceId1667格挡差异的场:",u1667.get("1667block_diff",0))
# 首差 action 分布
ia=collections.Counter(firstdiv(r)[0] for r in res)
print("首差 action 位置分布(前8):",dict(sorted(ia.items(),key=lambda x:(x[0] is None,x[0]))[:8]))
