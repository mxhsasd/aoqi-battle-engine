# -*- coding: utf-8 -*-
import json,statistics,math
D=json.load(open(r"F:\奥奇传说\aoqi-battle-engine\work\replay_compare_base303.json",encoding="utf-8"))
res=D["results"]
def unit_series(trace):
    # key -> list of (frame_idx, hp_norm)  以该单位历史最大hp归一
    seq={}
    for fi,act in enumerate(trace):
        sa=act.get("state_after") or {}
        for k,v in sa.items():
            hp=float(v.get("hp") or 0)
            seq.setdefault(k,[]).append((fi,hp))
    out={}
    for k,arr in seq.items():
        mx=max(h for _,h in arr)
        if mx<=0: continue
        # 按frame连续(缺帧跳过) 生成归一序列
        out[k]=[h/mx for _,h in arr]
    return out
def pearson(x,y):
    n=min(len(x),len(y))
    if n<3: return None
    x=x[:n];y=y[:n]
    mx=sum(x)/n;my=sum(y)/n
    sx=math.sqrt(sum((v-mx)**2 for v in x));sy=math.sqrt(sum((v-my)**2 for v in y))
    if sx<1e-9 or sy<1e-9: return None
    return sum((x[i]-mx)*(y[i]-my) for i in range(n))/(sx*sy)
rows=[]
for r in res:
    ot=r.get("official_trace") or []; et=r.get("engine_trace") or []
    os_=unit_series(ot); es=unit_series(et)
    common=set(os_)&set(es)
    rs=[]
    for k in common:
        v=pearson(os_[k],es[k])
        if v is not None: rs.append(v)
    rb=sum(rs)/len(rs) if rs else None
    # 终局血量相似度: 末帧每单位归一hp 的平均绝对差
    rows.append({"path":r.get("path",""),"win":r.get("winner_matches"),"r":rb,"nunits":len(rs),
                 "oa":len(ot),"ea":len(et)})
rs=[x["r"] for x in rows if x["r"] is not None]
def pct(lst,p):
    s=sorted(lst);k=(len(s)-1)*p;f=math.floor(k);c=math.ceil(k)
    return s[int(k)] if f==c else s[f]*(c-k)+s[c]*(k-f)
print("场次",len(rows),"有效",len(rs))
print("逐单位归一HP曲线相关 r: 均值%.4f 中位%.4f 最小%.3f 最大%.3f"%(sum(rs)/len(rs),statistics.median(rs),min(rs),max(rs)))
print("P10 %.3f P25 %.3f P75 %.3f P90 %.3f"%(pct(rs,.1),pct(rs,.25),pct(rs,.75),pct(rs,.9)))
for th in (0.95,0.9,0.8,0.7,0.5):
    print("  r>=%.2f : %d (%.0f%%)"%(th,sum(1 for v in rs if v>=th),100*sum(1 for v in rs if v>=th)/len(rs)))
winr=[x["r"] for x in rows if x["win"] and x["r"] is not None]
loser=[x["r"] for x in rows if (not x["win"]) and x["r"] is not None]
print("\n胜负一致场 平均r %.4f (n=%d)"%(sum(winr)/len(winr),len(winr)))
print("胜负不一致场 平均r %.4f (n=%d)"%(sum(loser)/len(loser),len(loser)))
json.dump({"summary":{"n":len(rs),"mean":sum(rs)/len(rs),"median":statistics.median(rs),"p10":pct(rs,.1),"p90":pct(rs,.9),
    "ge08":sum(1 for v in rs if v>=0.8),"ge09":sum(1 for v in rs if v>=0.9)},
    "rows":rows},open(r"F:\奥奇传说\aoqi-battle-engine\work\bloodline2.json","w",encoding="utf-8"),ensure_ascii=False)
print("\n已存 work\\bloodline2.json")
