from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.buff_catalog import describe_buff, parse_buff_changes, parse_initial_buff_ids


def _walk(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key in ("bfs", "initial_buff_ids"):
                for buff_id in parse_initial_buff_ids(child):
                    yield buff_id
            elif key in ("bd_bfs", "ad_bfs"):
                for token in parse_buff_changes(child):
                    if token["valid"]:
                        yield token["buff_id"]
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def scan(paths):
    counts = Counter()
    first_source = {}
    for path in paths:
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            print(f"skip {path}: {exc}", file=sys.stderr)
            continue
        for buff_id in _walk(raw):
            counts[buff_id] += 1
            first_source.setdefault(buff_id, path.name)
    return counts, first_source


def main(argv=None):
    parser = argparse.ArgumentParser(description="Scan replay Buff IDs by token frequency.")
    parser.add_argument("--replay-dir", type=Path, default=Path(r"F:\奥奇传说\replays"))
    parser.add_argument("--root", type=Path, action="append", default=[])
    parser.add_argument("--top", type=int, default=50)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args(argv)
    roots = args.root or [Path(r"F:\奥奇传说\战斗回放.json"), Path(r"F:\奥奇传说\战斗回放1.json")]
    paths = sorted(args.replay_dir.glob("*.json")) + roots
    paths = [path for path in paths if path.is_file()]
    counts, first_source = scan(paths)
    rows = []
    for buff_id, count in counts.most_common(args.top):
        row = describe_buff(buff_id)
        row.update({"count": count, "first_source": first_source[buff_id]})
        rows.append(row)
    report = {"sources": len(paths), "unique_buff_ids": len(counts),
              "tokens": sum(counts.values()), "top": rows}
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
