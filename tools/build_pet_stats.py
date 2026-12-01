from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from typing import Any, Dict, List, Set, Tuple

import openpyxl

import sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from engine.config import data_path
STATS_XLSX = data_path("stats_xlsx", "data/pet_stats.xlsx")
INDEX_XLSX = data_path("index_xlsx", "data/pet_index.xlsx")
OUT_JSON = os.path.join(ROOT, "data", "pet_stats_lingchu169.json")


def norm_name(name: Any) -> str:
    s = str(name or "").strip()
    return re.sub(r"^\[[^\]]+\]", "", s).strip()


def to_float(v: Any, default: float = 0.0) -> float:
    if v is None or v == "":
        return default
    return float(v)


def to_opt_float(v: Any) -> float | None:
    if v is None or v == "":
        return None
    return float(v)


def main() -> None:
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)

    wb_stats = openpyxl.load_workbook(STATS_XLSX, read_only=True, data_only=True)
    ws_stats = wb_stats["灵初169只"]
    pets: Dict[str, Dict[str, Any]] = {}
    alias_to_canonical: Dict[str, str] = {}

    for row in ws_stats.iter_rows(min_row=2, values_only=True):
        if not row or not row[1]:
            continue
        raw_name = str(row[1]).strip()
        cname = norm_name(raw_name)
        src_alias_raw = str(row[11] or "").strip()
        src_alias = norm_name(src_alias_raw)

        hp = to_float(row[4], 1_000_000.0)
        patk = to_float(row[5], 0.0)
        pdef = to_float(row[6], 0.0)
        matk = to_float(row[7], 0.0)
        mdef = to_float(row[8], 0.0)

        entry = {
            "canonical_name": cname,
            "raw_name": raw_name,
            "source_alias": src_alias,
            "attr": str(row[2] or "").strip(),
            "role": str(row[3] or "").strip(),
            "hp": hp,
            "patk": patk,
            "pdef": pdef,
            "matk": matk,
            "mdef": mdef,
            "atk": max(patk, matk),
            "def_val": max(pdef, mdef),
            "speed": to_float(row[9], 0.0),
            "crit_rate": to_float(row[12], 0.0) / 100.0,
            "anti_crit_rate": to_float(row[13], 0.0) / 100.0,
            "hit_rate": to_float(row[14], 0.0) / 100.0,
            "dodge_rate": to_float(row[15], 0.0) / 100.0,
            "pierce_rate": to_float(row[16], 0.0) / 100.0,
            "block_rate": to_float(row[17], 0.0) / 100.0,
            "enhance_point": to_opt_float(row[18]),
            "resist_point": to_opt_float(row[19]),
            "is_low_build": hp < 500_000.0,
        }
        pets[cname] = entry
        if src_alias and src_alias != cname and src_alias not in pets:
            alias_to_canonical.setdefault(src_alias, cname)
    wb_stats.close()

    # 从 124377 (1).xlsx 的 精灵对应索引 按 技能ID 聚类皮肤与 raceId
    wb_idx = openpyxl.load_workbook(INDEX_XLSX, read_only=True, data_only=True)
    ws_idx = wb_idx["精灵对应索引"]
    skill_groups: Dict[str, List[Tuple[int, str]]] = defaultdict(list)
    for row in ws_idx.iter_rows(min_row=6, values_only=True):
        if not row or row[0] is None or not row[1] or row[2] is None:
            continue
        rid = int(row[0])
        pname = norm_name(row[1])
        sid = str(row[2]).strip()
        if sid:
            skill_groups[sid].append((rid, pname))
    wb_idx.close()

    by_race_id: Dict[str, str] = {}
    for sid, items in skill_groups.items():
        matched_canonicals: List[str] = []
        for _rid, pname in items:
            if pname in pets:
                matched_canonicals.append(pname)
            elif pname in alias_to_canonical:
                matched_canonicals.append(alias_to_canonical[pname])
        if not matched_canonicals:
            continue
        # 优先选择直接存在于 pets 且名称唯一度最高者
        target_c = matched_canonicals[0]
        for rid, pname in items:
            by_race_id.setdefault(str(rid), target_c)
            if pname and pname not in pets and pname not in alias_to_canonical:
                alias_to_canonical[pname] = target_c

    payload = {
        "count": len(pets),
        "pets": pets,
        "by_race_id": by_race_id,
        "alias_to_canonical": alias_to_canonical,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"已生成面板缓存: {OUT_JSON}")
    print(f"  精灵本体数: {len(pets)}")
    print(f"  race_id 映射数: {len(by_race_id)}")
    print(f"  皮肤/别名映射数: {len(alias_to_canonical)}")


if __name__ == "__main__":
    main()
