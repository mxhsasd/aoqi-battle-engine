from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict

import openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_XLSX = r"F:\奥奇传说\奥奇传说_灵初调整.xlsx"
OUT_PATH = os.path.join(ROOT, "data", "client_skill_overrides.json")
BWIKI_PATH = os.path.join(ROOT, "data", "bwiki_pets_skills.json")

SLOT_MAP = {
    "普攻": "普通技描述",
    "超杀": "超杀技描述",
}


def build_overlay(xlsx_path: str, out_path: str) -> Dict[str, Any]:
    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    ws = wb["灵初技能明细"]

    pets_out: Dict[str, Dict[str, Any]] = {}
    slot_is_body: Dict[tuple[str, str], bool] = {}

    for r in range(2, ws.max_row + 1):
        pid, name, kind, skin_base, slot, sid, sname, desc, src, tags = [
            ws.cell(r, c).value for c in range(1, 11)
        ]
        if not name or not slot:
            continue
        raw_name = str(name).strip()
        if "(旧)" in raw_name or "（旧）" in raw_name:
            continue
        if slot not in SLOT_MAP:
            continue
        if str(src or "").strip() != "本记录":
            continue
        desc_s = str(desc or "").strip()
        if not desc_s or desc_s == "(缓存无描述)":
            continue

        cname = raw_name.replace("[灵初]", "").strip()
        is_body = str(kind or "").strip() == "本体"
        target_field = SLOT_MAP[slot]

        entry = pets_out.setdefault(
            cname,
            {"race_ids": [], "skills": {}},
        )
        if pid is not None:
            pid_i = int(pid)
            if pid_i not in entry["race_ids"]:
                entry["race_ids"].append(pid_i)

        prev_body = slot_is_body.get((cname, target_field), False)
        if target_field not in entry["skills"] or (is_body and not prev_body):
            entry["skills"][target_field] = desc_s
            slot_is_body[(cname, target_field)] = is_body

    bwiki_pets = {}
    if os.path.exists(BWIKI_PATH):
        with open(BWIKI_PATH, "r", encoding="utf-8") as f:
            bwiki_pets = json.load(f).get("pets", {})

    matched = sum(1 for cn in pets_out if cn in bwiki_pets)
    added = len(pets_out) - matched
    normal_cnt = sum(1 for v in pets_out.values() if "普通技描述" in v["skills"])
    super_cnt = sum(1 for v in pets_out.values() if "超杀技描述" in v["skills"])

    payload = {
        "source": os.path.basename(xlsx_path),
        "total_pets": len(pets_out),
        "matched_bwiki_pets": matched,
        "new_client_pets": added,
        "normal_count": normal_cnt,
        "super_count": super_cnt,
        "pets": pets_out,
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return payload


def main() -> None:
    ap = argparse.ArgumentParser(description="从灵初调整.xlsx导出客户端最新技能覆盖层")
    ap.add_argument("--xlsx", default=DEFAULT_XLSX)
    ap.add_argument("--out", default=OUT_PATH)
    args = ap.parse_args()
    res = build_overlay(args.xlsx, args.out)
    print(
        f"Generated {args.out}: total_pets={res['total_pets']}, "
        f"matched_bwiki={res['matched_bwiki_pets']}, new_client={res['new_client_pets']}, "
        f"normal={res['normal_count']}, super={res['super_count']}"
    )


if __name__ == "__main__":
    main()
