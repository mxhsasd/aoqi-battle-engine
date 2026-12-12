# -*- coding: utf-8 -*-
import json,statistics,math
from openpyxl import Workbook
from openpyxl.styles import Font
base=json.load(open(r"F:\奥奇传说\aoqi-battle-engine\work\replay_compare_base303.json",encoding="utf-8"))
res=base["results"]
bl=json.load(open(r"F:\奥奇传说\aoqi-battle-engine\work\bloodline2.json",encoding="utf-8"))["rows"]
assert len(res)==len(bl), (len(res),len(bl))
def firstdiv(r):
    ot=r.get("official_trace") or []; et=r.get("engine_trace") or []
    for i in range(min(len(ot),len(et))):
        eo=ot[i].get("targets",[]); ee=et[i].get("targets",[])
        if len(eo)!=len(ee): return i,"targets"
        for x,y in zip(eo,ee):
            if x.get("hp_damage")!=y.get("hp_damage"): return i,"hp_damage"
            if bool(x.get("crit"))!=bool(y.get("crit")): return i,"crit"
            if bool(x.get("block"))!=bool(y.get("block")): return i,"block"
    return min(len(ot),len(et)),"none"
def match_ratio(r):
    ot=r.get("official_trace") or []; et=r.get("engine_trace") or []
    n=min(len(ot),len(et))
    if n==0: return 0.0
    ok=0
    for i in range(n):
        eo=ot[i].get("targets",[]); ee=et[i].get("targets",[])
        eq=len(eo)==len(ee) and all(x.get("hp_damage")==y.get("hp_damage") and bool(x.get("crit"))==bool(y.get("crit")) and bool(x.get("block"))==bool(y.get("block")) for x,y in zip(eo,ee))
        if eq: ok+=1
    return ok/n
sel=[]
for i,(r,row) in enumerate(zip(res,bl)):
    if row.get("r") is not None and row["r"]>=0.8:
        fi,ff=firstdiv(r)
        sel.append({"idx":i,"file":str(r.get("path","") ).split("\\")[-1],
                    "r":round(row["r"],3),"win":r.get("winner_matches"),
                    "oa":len(r.get("official_trace") or []),"ea":len(r.get("engine_trace") or []),
                    "mr":round(match_ratio(r),3),"fdiv":ff,"fidx":fi,"res":r})
print("高保真基准集(r>=0.8)场数:",len(sel))
if sel:
    print("这些场内 平均逐动作匹配率 %.3f  平均首差action %.1f"%(sum(s["mr"] for s in sel)/len(sel),sum(s["fidx"] for s in sel)/len(sel)))
    from collections import Counter
    print("首差字段分布:",dict(Counter(s["fdiv"] for s in sel)))
    print("逐动作匹配率>=0.5的场:",sum(1 for s in sel if s["mr"]>=0.5))
    print("胜负一致:",sum(1 for s in sel if s["win"]),"/",len(sel))
# 写 xlsx
wb=Workbook(); ws=wb.active; ws["A1"]="高保真校准基准集（r>=0.8，共%d场）"%len(sel); ws["A1"].font=Font(bold=True,size=12)
ws.append([]); ws.append(["战报文件","场序号","r_相关","胜负一致","官行动","引行动","逐动作匹配率","首差字段","首差action"])
for s in sorted(sel,key=lambda z:-z["r"]):
    ws.append([s["file"],s["idx"],s["r"],s["win"],s["oa"],s["ea"],s["mr"],s["fdiv"],s["fidx"]])
for c,w in zip("ABCDEFGHI",(22,8,8,9,8,8,10,10,9)): ws.column_dimensions[c].width=w
out=r"F:\奥奇传说\数据\高保真校准基准集.xlsx"; wb.save(out); print("已存:",out)
# 存过滤后的 compare json（去掉大 trace 前的原样保留）
filtered={"summary":{"count":len(sel),"source":"replay_compare_base303.json","criterion":"pearson_r>=0.8"},
          "results":[s["res"] for s in sel]}
json.dump(filtered,open(r"F:\奥奇传说\aoqi-battle-engine\work\baseline_highfid.json","w",encoding="utf-8"),ensure_ascii=False)
print("已存 work\\baseline_highfid.json")
