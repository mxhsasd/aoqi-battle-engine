# -*- coding: utf-8 -*-
import json,statistics,collections,csv,os,glob
from openpyxl import Workbook
from openpyxl.styles import Font
D=json.load(open(r"F:\奥奇传说\aoqi-battle-engine\work\replay_compare_all.json",encoding="utf-8"))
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
ratio={s:statistics.median(v) for s,v in bs.items() if len(v)>=8}
cand=[p for p in glob.glob(r"F:\奥奇传说\数据\*.csv") if ("倍率" in os.path.basename(p))]
print("候选倍率CSV:",cand[:5])
cur={}
for p in cand:
    try:
        with open(p,encoding="utf-8-sig") as f:
            rd=list(csv.reader(f))
            if not rd: continue
            head=rd[0]
            def idx(*names):
                for n in names:
                    for i,h in enumerate(head):
                        if n in h: return i
                return None
            i_id=idx("技能ID","技能id","id"); i_mult=idx("倍率","mult","rate")
            if i_id is None or i_mult is None: continue
            for row in rd[1:]:
                try:
                    sid=str(row[i_id]).strip(); m=float(str(row[i_mult]).replace("%","").replace(",",""))
                    if sid and sid not in cur: cur[sid]=m
                except: pass
            print("用文件:",os.path.basename(p),"列:",head[:8],"已载倍率",len(cur)); break
    except Exception as e: print("读失败",p,e)
rows=[]
for s,rt in ratio.items():
    if s in cur:
        cm=cur[s]; rm=cm*rt
        rows.append((s,len(bs[s]),round(rt,2),cm,round(rm,1),round((rt-1)*100,0)))
rows.sort(key=lambda x:-abs(x[2]-1))
print("\n修正建议条数:",len(rows))
print("技能ID 样本 官/引比 现倍率 建议倍率 变动%")
for r in rows[:20]: print(r)
wb=Workbook(); ws=wb.active; ws["A1"]="技能倍率修正建议（基于首差伤害比）"; ws["A1"].font=Font(bold=True,size=12)
ws.append([]); ws.append(["技能ID","样本数","官/引比","现倍率%","建议倍率%","变动%","备注"])
for r in rows:
    note="引擎偏低→上调" if r[2]>1.1 else ("引擎偏高→下调" if r[2]<0.9 else "接近")
    ws.append(list(r)+[note])
for c,w in zip("ABCDEFG",(12,8,10,10,10,8,16)): ws.column_dimensions[c].width=w
w2=wb.create_sheet("单位面板特例")
w2.append(["单位key","引擎hp/官方hp","建议"])
for k,v,_n in [("0:3398",4.211,"重取面板"),("1:3337",3.508,"重取面板"),("0:3397",2.028,"重取面板"),("1:3404",1.902,"重取面板")]:
    w2.append([k,v,_n])
out=r"F:\奥奇传说\数据\技能倍率修正建议.xlsx"; wb.save(out); print("\n已存:",out)
