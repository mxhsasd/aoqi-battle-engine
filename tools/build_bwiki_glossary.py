from __future__ import annotations

import json
import os
import re
from typing import Dict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_PATH = os.path.join(ROOT, "data", "bwiki_glossary_raw.txt")
OUT_PATH = os.path.join(ROOT, "data", "bwiki_glossary.json")


def main() -> None:
    with open(RAW_PATH, "r", encoding="utf-8") as f:
        text = f.read()

    era = "shenyun"
    kind = "common"
    sections: Dict[str, Dict[str, str]] = {
        "shenyun_common": {},
        "shenyun_exclusive": {},
        "lingchu_common": {},
        "lingchu_exclusive": {},
    }

    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s == "==神运词条效果==":
            era = "shenyun"
            continue
        if s == "==灵初词条效果==":
            era = "lingchu"
            continue
        if s == "===通用词条===":
            kind = "common"
            continue
        if s == "===专属词条===":
            kind = "exclusive"
            continue

        m = re.match(r"^'''\[([^\]]+)\]'''+：\s*(.+)$", s)
        if m:
            key = m.group(1).strip()
            desc = m.group(2).strip().replace("<br>", "\n")
            desc = desc.replace("'''", "")
            sections[f"{era}_{kind}"][key] = desc

    payload = {
        "counts": {k: len(v) for k, v in sections.items()},
        "sections": sections,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"已生成 BWIKI 结构化词条字典: {OUT_PATH}")
    for k, v in payload["counts"].items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
