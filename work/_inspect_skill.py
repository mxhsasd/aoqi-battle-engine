# -*- coding: utf-8 -*-
import json
st=json.load(open(r"F:\奥奇传说\aoqi-battle-engine\data\skill_text.json",encoding="utf-8"))
print("skill_text 类型:",type(st).__name__,"len:",len(st) if hasattr(st,'__len__') else '?')
if isinstance(st,dict):
    k=list(st.keys())[:3]; print("样例键:",k)
    for kk in k: print(kk,"=>",json.dumps(st[kk],ensure_ascii=False)[:300])
    # 找目标技能
    for sid in ["207605","207683","216932","207356"]:
        print("\n[skill_text]",sid,":",json.dumps(st.get(sid),ensure_ascii=False)[:400] if sid in st else "不存在")
elif isinstance(st,list):
    print("首元素:",json.dumps(st[0],ensure_ascii=False)[:400])
ov=json.load(open(r"F:\奥奇传说\aoqi-battle-engine\data\client_skill_overrides.json",encoding="utf-8"))
print("\n\nclient_skill_overrides 类型:",type(ov).__name__,"len:",len(ov) if hasattr(ov,'__len__') else '?')
if isinstance(ov,dict):
    kk=list(ov.keys())[:3]; 
    for x in kk: print(x,"=>",json.dumps(ov[x],ensure_ascii=False)[:300])
bw=json.load(open(r"F:\奥奇传说\aoqi-battle-engine\data\bwiki_pets_skills.json",encoding="utf-8"))
print("\nbwiki_pets_skills 类型:",type(bw).__name__,"len:",len(bw) if hasattr(bw,'__len__') else '?')
if isinstance(bw,dict):
    for x in list(bw.keys())[:2]: print(x,"=>",json.dumps(bw[x],ensure_ascii=False)[:300])
