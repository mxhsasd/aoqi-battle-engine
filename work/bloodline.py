# -*- coding: utf-8 -*-
import json,statistics,math
from openpyxl import Workbook
from openpyxl.styles import Font
D=json.load(open(r"F:\奥奇传说\aoqi-battle-engine\work\replay_compare_base303.json",encoding="utf-8"))
res=D["results"]
def team_series(trace,pre):
    # 每个 action 后 两队总血量
    a=[];bb=[]
    for act in trace:
        sa=act.get("state_after") or {}
        s0=sum(float(v.get("hp") or 0) for k,v in sa.items() if k.startswith("0:"))
        s1=sum(float(v.get("hp") or 0) for k,v in sa.items() if k.startswith("1:"))
        a.append(s0);bb.append(s1)
    return a,bb
def pearson(x,y):
    n=min(len(x),len(y))
    if n<2: return None
    x=x[:n];y=y[:n]
    mx=sum(x)/n;my=sum(y)/n
    sx=math.sqrt(sum((v-mx)**2 for v in x));sy=math.sqrt(sum((v-my)**2 for v in y))
    if sx==0 or sy==0: return 1.0 if abs(mx-my)<1e-6 else 0.0
    cov=sum((x[i]-mx)*(y[i]-my) for i in range(n))
    return cov/(sx*sy)
rows=[]
for r in res:
    ot=r.get("official_trace") or []; et=r.get("engine_trace") or []
    o0,o1=team_series(ot,1); e0,e1=team_series(et,1)
    # prepend 初始满血(取各队历史最大)
    if o0: o0=[max(o0)+1e-9]+o0
    # 用各自首帧前的最大hp近似初始：直接 prepend max
    if o0 and e0:
        o0=[max(o0)]+o0[1:] if False else [max(o0)]+o0[1:]
    r0=pearson(o0,e0); r1=pearson(o1,e1)
    vals=[v for v in (r0,r1) if v is not None]
    rb=sum(vals)/len(vals) if vals else None
    rows.append({"path":r.get("path",""),"winner":r.get("winner_matches"),
                 "r0":r0,"r1":r1,"r":rb,"oa":len(ot),"ea":len(et),
                 "owinner":r.get("official_winner"),"ewinner":r.get("engine_winner")})
rs=[x["r"] for x in rows if x["r"] is not None]
def pct(lst,p):
    s=sorted(lst); import math as m; k=(len(s)-1)*p; f=m.floor(k); c=m.ceil(k)
    if f==c: return s[int(k)]
    return s[f]*(c-k)+s[c]*(k-f)
print("场次",len(rows),"有效相关性",len(rs))
print("血量曲线相关 r: 均值%.4f 中位%.4f 最小%.3f 最大%.4f"%(sum(rs)/len(rs),statistics.median(rs),min(rs),max(rs)))
print("P10 %.4f P25 %.4f P75 %.4f P90 %.4f"%(pct(rs,.1),pct(rs,.25),pct(rs,.75),pct(rs,.9)))
for th in (0.99,0.95,0.9,0.8,0.5):
    print("  r>=%.2f : %d 场 (%.0f%%)"%(th,sum(1 for v in rs if v>=th),100*sum(1 for v in rs if v>=th)/len(rs)))
# 与胜负一致性关系
winr=[x["r"] for x in rows if x["winner"] and x["r"] is not None]
loser=[x["r"] for x in rows if (not x["winner"]) and x["r"] is not None]
if winr: print("\n胜负一致场 平均r %.4f (n=%d)"%(sum(winr)/len(winr),len(winr)))
if loser: print("胜负不一致场 平均r %.4f (n=%d)"%(sum(loser)/len(loser),len(loser)))
# xlsx
wb=Workbook(); ws=wb.active; ws["A1"]="Engine 血量曲线相关性 vs 官方 (303场)"; ws["A1"].font=Font(bold=True,size=12)
ws.append([]); ws.append(["指标","值"])
ws.append(["有效场次",len(rs)])
ws.append(["r 均值",round(sum(rs)/len(rs),4)])
ws.append(["r 中位",round(statistics.median(rs),4)])
ws.append(["r P10/P25/P75/P90","%.3f / %.3f / %.3f / %.3f"%(pct(rs,.1),pct(rs,.25),pct(rs,.75),pct(rs,.9))])
for th in (0.99,0.95,0.9,0.8,0.5):
    ws.append(["r>=%.2f 占比"%th,"%d (%.0f%%)"%(sum(1 for v in rs if v>=th),100*sum(1 for v in rs if v>=th)/len(rs))])
w2=wb.create_sheet("逐场相关性")
w2.append(["战报","胜负一致","r_team0","r_team1","r_综合","官行动","引行动","官胜","引胜"])
for x in rows:
    w2.append([str(x["path"]).split("\\")[-1],x["winner"],
               None if x["r0"] is None else round(x["r0"],3),
               None if x["r1"] is None else round(x["r1"],3),
               None if x["r"] is None else round(x["r"],3),
               x["oa"],x["ea"],x["owinner"],x["ewinner"]])
out=r"F:\奥奇传说\数据\引擎血量走势相关性.xlsx"; wb.save(out); print("\n已存:",out)
