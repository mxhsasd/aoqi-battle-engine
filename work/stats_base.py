# -*- coding: utf-8 -*-
import json,statistics,collections
def load(p): return json.load(open(p,encoding="utf-8"))
def metrics(path,label):
    D=load(path); res=D.get("results") or []
    win=sum(1 for r in res if r.get("winner_matches"))
    def fd(r):
        ot=r.get("official_trace") or []; et=r.get("engine_trace") or []
        for i in range(min(len(ot),len(et))):
            eo=ot[i].get("targets",[]); ee=et[i].get("targets",[])
            if len(eo)!=len(ee): return i,"targets"
            for x,y in zip(eo,ee):
                if x.get("hp_damage")!=y.get("hp_damage"): return i,"hp_damage"
                if bool(x.get("crit"))!=bool(y.get("crit")): return i,"crit"
                if bool(x.get("block"))!=bool(y.get("block")): return i,"block"
        return min(len(ot),len(et)),"none"
    lead=[];fld=collections.Counter();full=0
    for r in res:
        i,f=fd(r);lead.append(i);fld[f]+=1
        ot=r.get("official_trace") or [];et=r.get("engine_trace") or []
        if f=="none" and len(ot)==len(et) and len(ot)>0: full+=1
    print(f"\n== {label} 场次{len(res)} 胜负{win}({100*win/len(res):.1f}%) ==")
    print(f"首差前导 均值{sum(lead)/len(lead):.2f} 中位{statistics.median(lead):.0f} 最大{max(lead)} 完全一致{full}")
    print("首差字段",dict(fld))
metrics(r"F:\奥奇传说\aoqi-battle-engine\work\replay_compare_base303.json","基线303(同工具)")
metrics(r"F:\奥奇传说\aoqi-battle-engine\work\replay_compare_multfix.json","倍率修正303")
