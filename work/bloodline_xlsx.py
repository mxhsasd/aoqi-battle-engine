# -*- coding: utf-8 -*-
import json,statistics,math
from openpyxl import Workbook
from openpyxl.styles import Font
D=json.load(open(r"F:\奥奇传说\aoqi-battle-engine\work\bloodline2.json",encoding="utf-8"))
s=D["summary"]; rows=D["rows"]
wb=Workbook(); ws=wb.active; ws["A1"]="Engine 血量走势相关性 vs 官方（逐单位归一HP曲线, 303场）"; ws["A1"].font=Font(bold=True,size=12)
ws.append([]); ws.append(["指标","值"])
ws.append(["有效场次",s["n"]]); ws.append(["r 均值",round(s["mean"],4)]); ws.append(["r 中位",round(s["median"],4)])
ws.append(["r P10 / P90","%.3f / %.3f"%(s["p10"],s["p90"])])
ws.append(["r>=0.9 场数","%d (%.0f%%)"%(s["ge09"],100*s["ge09"]/s["n"])])
ws.append(["r>=0.8 场数","%d (%.0f%%)"%(s["ge08"],100*s["ge08"]/s["n"])])
ws.append([]); ws.append(["参照: 团队总血曲线(粗口径) 均值0.431 中位0.442"])
w2=wb.create_sheet("逐场相关性")
w2.append(["战报","胜负一致","r_逐单位","单位数","官行动","引行动"])
for x in sorted([r for r in rows if r.get("r") is not None],key=lambda z:-z["r"]):
    w2.append([str(x["path"]).split("\\")[-1],x["win"],round(x["r"],3),x["nunits"],x["oa"],x["ea"]])
out=r"F:\奥奇传说\数据\引擎血量走势相关性.xlsx"; wb.save(out); print("已存:",out)
