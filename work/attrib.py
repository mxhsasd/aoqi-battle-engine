# -*- coding: utf-8 -*-
import json,statistics,collections
from openpyxl import Workbook
from openpyxl.styles import Font
D=json.load(open(r"F:\奥奇传说\aoqi-battle-engine\work\replay_compare_all.json",encoding="utf-8"))
res=D["results"]
def firsthp(r):
    ot=r.get("official_trace") or []; et=r.get("engine_trace") or []
    for i in range(min(len(ot),len(et))):
        for x,y in zip(ot[i].get("targets",[]),et[i].get("targets",[])):
            if x.get("hp_damage")!=y.get("hp_damage") and x.get("hp_damage") and y.get("hp_damage"):
                return i,ot[i],et[i],x,y
    return None,None,None,None,None
ev=[]
for r in res:
    i,oa,ea,ox,oy=firsthp(r)
    if oa is None: continue
    o=float(ox["hp_damage"]); e=float(oy["hp_damage"])
    if e==0: continue
    ev.append({"ratio":o/e,"o":o,"e":e,"skill":str(ea.get("skill_id")),"atype":ea.get("attack_type",""),"race":ea.get("race_id",""),"def":ox.get("key",""),"ocrit":ox.get("crit"),"ecrit":oy.get("crit"),"oblock":ox.get("block"),"eblock":oy.get("block")})
rat=[x["ratio"] for x in ev]
print("首差hp事件:",len(ev))
print("官方/引擎 伤害比 中位%.2f P10 %.2f P25 %.2f P75 %.2f P90 %.2f"%(statistics.median(rat),*[statistics.quantiles(rat,n=10)[i] for i in (0,2,6,8)]))
print("引擎高估(比<1):%d  低估(比>1):%d"%(sum(1 for x in rat if x<1),sum(1 for x in rat if x>1)))
# by attack_type
bt=collections.defaultdict(list)
for x in ev: bt[x["atype"]].append(x["ratio"])
print("\n按攻击类型:")
for k,v in bt.items(): print("  %s n=%d 中位比%.2f"%(k,len(v),statistics.median(v)))
# by skill
bs=collections.defaultdict(list)
for x in ev: bs[x["skill"]].append(x["ratio"])
top=sorted(bs.items(),key=lambda kv:-len(kv[1]))[:12]
print("\n按技能(命中数top, 中位比=官/引):")
for s,v in top: print("  技能%s n=%d 中位比%.2f"%(s,len(v),statistics.median(v)))
# ---- HP 面板对比: 每单位跨轨迹最大hp ----
def maxhp(trace):
    m={}
    for a in trace:
        for k,h in (a.get("state_after") or {}).items():
            hp=(h or {}).get("hp")
            if hp is None: continue
            if k not in m or hp>m[k]: m[k]=float(hp)
    return m
hp_pair=[]
for r in res:
    om=maxhp(r.get("official_trace") or []); em=maxhp(r.get("engine_trace") or [])
    for k in set(om)&set(em):
        if em[k]>0 and om[k]>0:
            hp_pair.append((k,om[k],em[k],em[k]/om[k]))
# 每单位取中位
byunit=collections.defaultdict(list)
for k,o,e,rr in hp_pair: byunit[k].append(rr)
unitr=[]
for k,v in byunit.items(): unitr.append((k,statistics.median(v),len(v)))
unitr.sort(key=lambda x:-abs(x[1]-1))
allrat=[u[1] for u in unitr]
print("\nHP面板对比: 单位数%d 引擎/官方hp比中位%.3f"%(len(unitr),statistics.median(allrat)))
print("偏差最大单位(top8, 引擎/官方hp):")
for u in unitr[:8]: print("  %s 比%.3f (n=%d)"%(u[0],u[1],u[2]))
# ---- 写 xlsx ----
wb=Workbook(); ws=wb.active; ws["A1"]="伤害数值·首差归因 & 面板核对"; ws["A1"].font=Font(bold=True,size=13)
def sec(title,rows,start):
    ws.cell(row=start,column=1,value=title).font=Font(bold=True)
    r=start+1; ws.cell(row=r,column=1,value="键"); 
    for j,_ in enumerate(rows[0],2): pass
    r+=1
    for row in rows:
        for j,v in enumerate(row,1): ws.cell(row=r,column=j,value=v)
        r+=1
    return r+1
r=3
ws.cell(row=r,column=1,value="首差hp事件数"); ws.cell(row=r,column=2,value=len(ev)); r+=1
ws.cell(row=r,column=1,value="官方/引擎伤害比 中位"); ws.cell(row=r,column=2,value=round(statistics.median(rat),3)); r+=1
ws.cell(row=r,column=1,value="引擎高估场(<1)/低估场(>1)"); ws.cell(row=r,column=2,value=f"{sum(1 for x in rat if x<1)}/{sum(1 for x in rat if x>1)}"); r+=2
r=sec("按攻击类型",[("攻击类型","样本","中位比")]+[(k,len(v),round(statistics.median(v),3)) for k,v in bt.items()],r)
r=sec("按技能(命中数top)",[("技能ID","样本","中位比")]+[(s,len(v),round(statistics.median(v),3)) for s,v in top],r)
r=sec("HP面板偏差最大单位(引擎/官方)",[("单位key","引擎hp/官方hp","样本")]+[(u[0],round(u[1],3),u[2]) for u in unitr[:15]],r)
# 明细页
w2=wb.create_sheet("首差事件明细")
w2.append(["技能ID","攻击类型","攻方raceId","受击key","官方伤害","引擎伤害","官/引比","官暴","引暴","官格","引格"])
for x in ev: w2.append([x["skill"],x["atype"],x["race"],x["def"],x["o"],x["e"],round(x["ratio"],3),x["ocrit"],x["ecrit"],x["oblock"],x["eblock"]])
out=r"F:\奥奇传说\数据\伤害数值_首差归因.xlsx"; wb.save(out); print("\n已存:",out)
