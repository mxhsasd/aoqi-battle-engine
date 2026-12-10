from __future__ import annotations

import json
import os
import re
import csv
from collections import defaultdict
from typing import Any, Dict, Iterable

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


def build_race_id_map(
    index_rows: Iterable[tuple],
    pets: Dict[str, Any],
    official_races: Dict[str, Dict[str, Any]],
    skin_parents: Dict[str, str],
) -> Dict[str, str]:
    race_ids = set()
    for row in index_rows:
        if not row or row[0] is None or row[2] is None or not str(row[2]).strip():
            continue
        race_ids.add(str(int(row[0])))

    result: Dict[str, str] = {}
    for race_id in race_ids:
        current_id = race_id
        seen = set()
        while current_id and current_id not in seen:
            seen.add(current_id)
            official = official_races.get(current_id)
            pet_name = norm_name(official.get("名称")) if official else ""
            if pet_name in pets:
                result[race_id] = pet_name
                break
            current_id = skin_parents.get(current_id, "")
    return result


def build_index_alias_map(
    index_rows: Iterable[tuple],
    pets: Dict[str, Any],
    source_aliases: Dict[str, str],
) -> Dict[str, str]:
    skill_names: Dict[str, list[str]] = defaultdict(list)
    skill_canonicals: Dict[str, set[str]] = defaultdict(set)
    for row in index_rows:
        if not row or len(row) < 3 or row[1] is None or row[2] is None:
            continue
        name = norm_name(row[1])
        skill_id = str(row[2]).strip()
        if not name or not skill_id:
            continue
        skill_names[skill_id].append(name)
        canonical = name if name in pets else source_aliases.get(name, "")
        if canonical in pets:
            skill_canonicals[skill_id].add(canonical)

    alias_targets: Dict[str, set[str]] = defaultdict(set)
    for skill_id, names in skill_names.items():
        canonicals = skill_canonicals.get(skill_id, set())
        if len(canonicals) != 1:
            continue
        canonical = next(iter(canonicals))
        for name in names:
            if name not in pets:
                alias_targets[name].add(canonical)
    return {
        name: next(iter(canonicals))
        for name, canonicals in alias_targets.items()
        if len(canonicals) == 1 and name not in source_aliases
    }


def load_official_identity_tables() -> tuple[Dict[str, Dict[str, Any]], Dict[str, str]]:
    race_path = os.path.join(ROOT, "data", "client_tables", "01_精灵种族值.csv")
    skin_path = os.path.join(ROOT, "data", "client_tables", "14_皮肤配置表.csv")
    identity_links_path = os.path.join(ROOT, "data", "client_tables", "16_同源外观派生关系.csv")
    with open(race_path, "r", encoding="utf-8-sig", newline="") as stream:
        official_races = {
            str(row["种族ID"]): row
            for row in csv.DictReader(stream)
            if row.get("种族ID")
        }

    candidates: Dict[str, set[str]] = {}
    with open(skin_path, "r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            try:
                configs = json.loads(row.get("availablePets") or "[]")
            except (TypeError, json.JSONDecodeError):
                continue
            if not isinstance(configs, list):
                continue
            for config in configs:
                if not isinstance(config, dict):
                    continue
                race_id = str(config.get("raceId", "")).strip()
                parent_id = str(config.get("raceIdNeed", "")).strip()
                if race_id and parent_id and parent_id != "0":
                    candidates.setdefault(race_id, set()).add(parent_id)
    with open(identity_links_path, "r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            race_id = str(row.get("race_id", "")).strip()
            parent_id = str(row.get("parent_race_id", "")).strip()
            if race_id and parent_id and parent_id != "0":
                candidates.setdefault(race_id, set()).add(parent_id)
    skin_parents = {
        race_id: next(iter(parent_ids))
        for race_id, parent_ids in candidates.items()
        if len(parent_ids) == 1
    }
    return official_races, skin_parents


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

    # Resolve each race ID from its own name; shared skill IDs do not imply shared identity.
    wb_idx = openpyxl.load_workbook(INDEX_XLSX, read_only=True, data_only=True)
    ws_idx = wb_idx["精灵对应索引"]
    index_rows = list(ws_idx.iter_rows(min_row=6, values_only=True))
    official_races, skin_parents = load_official_identity_tables()
    by_race_id = build_race_id_map(
        index_rows,
        pets,
        official_races,
        skin_parents,
    )
    index_aliases = build_index_alias_map(index_rows, pets, alias_to_canonical)
    for alias, canonical in index_aliases.items():
        alias_to_canonical.setdefault(alias, canonical)
    wb_idx.close()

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
