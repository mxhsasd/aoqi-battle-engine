# -*- coding: utf-8 -*-
import json,os
def load(p):
    try: return json.load(open(p,encoding="utf-8"))
    except Exception as e: return {"__err__":str(e)}
def stats(path,label):
    D=load(path)
    if "__err__" in D: print(label,"读取失败",D["__err__"]); return
    res=D.get("results") or D.get("reports") or []
    n=len(res)
    g={"oh":0,"oc":0,"ob":0,"eh":0,"ec":0,"eb":0}
    win_ok=0; full=0; fdiv=[]; 
    for r in res:
        ot=r.get("official_trace") or []; et=r.get("engine_trace") or []
        for a in ot:
            for t in a.get("targets",[]):
                if t.get("hp_damage") is None: continue
                g["oh"]+=1
                if t.get("crit"): g["oc"]+=1
                if t.get("block"): g["ob"]+=1
        for a in et:
            for t in a.get("targets",[]):
                if t.get("hp_damage") is None: continue
                g["eh"]+=1
                if t.get("crit"): g["ec"]+=1
                if t.get("block"): g["eb"]+=1
        # 首差 action (前导完全匹配长度)
        m=0
        for i in range(min(len(ot),len(et))):
            eo=ot[i].get("targets",[]); ee=et[i].get("targets",[])
            ok=True
            if len(eo)!=len(ee): ok=False
            else:
                for x,y in zip(eo,ee):
                    if x.get("hp_damage")!=y.get("hp_damage") or bool(x.get("crit"))!=bool(y.get("crit")) or bool(x.get("block"))!=bool(y.get("block")):
                        ok=False;break
            if not ok: break
            m+=1
        fdiv.append(m)
        if m==len(ot) and len(ot)==len(et): full+=1
    R=lambda a,bb:100*a/bb if bb else 0
    print(f"\n==== {label}  文件={os.path.basename(path)}  场次={n} ====")
    print(f"引擎命中{g['eh']} 官方命中{g['oh']}")
    print(f"暴击率 官{R(g['oc'],g['oh']):.1f}%  引{R(g['ec'],g['eh']):.1f}%")
    print(f"格挡率 官{R(g['ob'],g['oh']):.1f}%  引{R(g['eb'],g['eh']):.1f}%")
    if fdiv:
        import statistics
        print(f"首差前导匹配(行动) 中位{statistics.median(fdiv):.0f}  均值{sum(fdiv)/len(fdiv):.1f}  完全一致{full}场")
stats(r"F:\奥奇传说\aoqi-battle-engine\work\replay_compare_all.json","BEFORE(原始)")
stats(r"F:\奥奇传说\aoqi-battle-engine\work\replay_compare_after.json","AFTER(crit offset=0.12)")
# 也打印 after 顶层摘要键
D=load(r"F:\奥奇传说\aoqi-battle-engine\work\replay_compare_after.json")
print("\nafter 顶层键:",[k for k in D.keys()][:10])
