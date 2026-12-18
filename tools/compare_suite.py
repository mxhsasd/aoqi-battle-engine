"""同一份逐场结果同时服务胜负与 Shape 验收。

显式 seed、真实报告下标、原始输入文件与 trial 模式都记录在结果里。
Shape 仍按报告路径+下标+seed+模式对齐，不把不同输入的第 N 行当作同一场。
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path

from engine.data_loader import extract_reports, load_battle_from_replay
from engine.replay_compare import compare_bundle


TRIAL_REPLAYS = {"战斗回放35.json", "战斗回放36.json"}
DEFAULT_MIN_RATIO = 0.90


def fingerprint(result):
    return (os.path.normcase(os.path.abspath(result["path"])), result["report_index"], result["seed"],
            result.get("trial", False), result.get("loaded_report_index"),
            tuple(sorted((result.get("profile") or {}).items(), key=lambda kv: kv[0])))


def collect(paths, *, seed, trial_names=TRIAL_REPLAYS, profile=None):
    """逐个官方报告比较；失败留在原始坐标，不静默移除预处理记录。"""
    results, errors = [], []
    for path in paths:
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            reports = extract_reports(raw)
        except Exception as exc:
            errors.append({"path": str(path), "report_index": None,
                           "error": f"{type(exc).__name__}: {exc}"})
            continue
        if not reports:
            errors.append({"path": str(path), "report_index": None, "error": "空战报（0 报告）"})
            continue
        digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        for index in range(len(reports)):
            trial = Path(path).name in trial_names
            try:
                bundle = load_battle_from_replay(str(path), index, trial=trial)
                out = compare_bundle(bundle, seed, profile)
            except Exception as exc:
                errors.append({"path": str(path), "report_index": index, "trial": trial,
                               "error": f"{type(exc).__name__}: {exc}"})
                continue
            # report_index 必须来自 extract_reports，而非 loader 的战前快照偏移。
            out["report_index"] = index
            out["loaded_report_index"] = next((j for j, report in enumerate(reports)
                                                if report is bundle.raw_br), None)
            out["trial"] = trial
            out["source_sha256"] = digest
            results.append(out)
    return results, errors


def make_payload(results, errors, *, seed, meta=None):
    # 落盘的路径随机器而变化，校验形状快照时不依赖它；报告归属仍用完整路径。
    comparable = [{k: v for k, v in row.items() if k not in ("source_sha256", "battle", "baseline_r", "baseline_exact")}
                  for row in results]
    totals = {
        "reports": len(results), "errors": len(errors),
        "winner_matches": sum(bool(r["winner_matches"]) for r in results),
        "exact_traces": sum(r["first_divergence"] is None for r in results),
    }
    return {"schema": 1, "seed": seed, **(meta or {}), "summary": totals,
            "results": results, "errors": errors, "comparable": comparable}


def load_payload(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if raw.get("schema") != 1 or "comparable" not in raw:
        raise ValueError("需要 report_index、seed、trial 完整的 schema=1 回归结果")
    if raw["summary"]["reports"] != len(raw["results"]):
        raise ValueError("汇总报告数与逐场结果不一致")
    return raw


def guard_results(payload, guard):
    """校验逐场输入及同一套结果的验收；不使用位置、默认胜者或旧缓存计分。"""
    base = guard.get("basis") or {}
    if not base:
        raise ValueError("形状守护缺少来源快照")
    if payload.get("schema") != 1 or payload.get("seed") != base["seed"]:
        raise ValueError("结果版本或 seed 与形状守护不同")
    if payload["summary"]["reports"] != len(payload["results"]):
        raise ValueError("汇总报告数与逐场结果不一致")
    rows = canonicalize_rows(payload)["comparable"]
    if (len(rows) != len(payload["comparable"]) or
            any(row.get("report_index") != canonical.get("report_index") or
                fingerprint(row) != fingerprint(canonical) for row, canonical in zip(rows, payload["comparable"]))):
        raise ValueError("规范化后逐场结果不一致")
    if not all(isinstance(r, dict) and r.get("seed") == base["seed"] for r in rows):
        raise ValueError("逐场结果 seed 缺失或不一致")
    if payload.get("errors"):
        raise ValueError("存在读取或执行异常")
    if len(rows) != base.get("reports", len(rows)):
        raise ValueError("成功报告总数与观察快照不一致")
    if len(rows) <= max(guard.get("highfid_indices", []), default=-1):
        raise ValueError("历史形状索引超出本次结果范围")
    if any(not math.isfinite(float(r[key])) for r in rows
           for key in ("official_winner", "engine_winner")):
        raise ValueError("胜负结果不是有限数值")
    for r in rows:
        if r["winner_matches"] != (r["official_winner"] == r["engine_winner"]):
            raise ValueError("胜负标记与引擎实际胜者不一致")
    by_key = {fingerprint(r): r for r in rows}
    if len(by_key) != len(rows):
        raise ValueError("结果含重复身份，须保留输入、报告号、seed 和模式")
    expected_rows = base.get("cases", [])
    if isinstance(expected_rows, dict):
        expected_rows = list(expected_rows.values())
    observation = {fingerprint(r): r for r in expected_rows}
    if not observation:
        return rows
    if len(observation) != len(rows):
        raise ValueError("本次输入与观察快照未逐一对齐")
    from tools.regress_shape import battle_r
    for key, actual in by_key.items():
        expected = observation.get(key)
        if expected is None:
            raise ValueError(f"观察输入 profile/scene/模式身份不符或缺失：{actual['path']}#{actual['report_index']}")
        for name in ("profile", "scene", "stats_provenance", "official_winner", "winner_matches"):
            if expected.get(name) != actual.get(name):
                raise ValueError(f"观察输入 {name} 不符：{expected['path']}#{expected['report_index']}")
        if expected.get("official_trace") != actual.get("official_trace"):
            raise ValueError(f"官方轨迹不符：{expected['path']}#{expected['report_index']}")
        if expected.get("independent") is False:
            for field in ("highfid_r", "baseline_r"):
                old_r = expected.get(field)
                if old_r is not None:
                    actual_r = battle_r(actual)
                    if actual_r is None or actual_r < old_r - 0.05:
                        raise ValueError(f"形状掉线或无法计分：{expected['path']}#{expected['report_index']}")
    if not all(math.isfinite(row['observed_r']) for row in observation.values() if row.get('observed_r') is not None):
        raise ValueError("形状参考不是有限数值")
    return rows


def summary_value(payload, field, blind_names=frozenset()):
    """用逐场结果重算胜负，不信任可能与结果不同步的总数缓存。"""
    rows = payload["comparable"]
    if field == "total":
        return len(rows) + len(payload.get("errors") or [])
    if field == "wins":
        return sum(bool(r["winner_matches"]) for r in rows)
    if field == "blind_wins":
        return sum(bool(r["winner_matches"]) for r in rows if Path(r["path"]).name in blind_names)
    if field == "blind_total":
        return sum(Path(r["path"]).name in blind_names for r in rows)
    raise ValueError(f"未知验收指标：{field}")


def manifest_sha(paths):
    h = hashlib.sha256()
    for p in paths:
        h.update(Path(p).name.encode("utf-8"))
        h.update(hashlib.sha256(Path(p).read_bytes()).digest())
    return h.hexdigest()


def normalized_case(row):
    return json.loads(json.dumps(row, ensure_ascii=False))


def canonicalize_rows(payload):
    """把旧导出中被过滤了 path 行的字段恢复到每条记录，不重建/重排坐标。"""
    rows, comp = payload["results"], payload["comparable"]
    identical = len(rows) == len(comp) and all(
        all(r.get(k) == c.get(k) for k in c) for r, c in zip(rows, comp))
    if not identical:
        raise ValueError("results 与 comparable 逐行不一致，不能恢复输入身份")
    keys = ("profile", "stats_provenance", "seed", "scene", "official_winner", "engine_winner",
            "winner_matches", "coverage", "missing_stats", "official_actions", "engine_actions",
            "raw_records", "first_divergence", "official_trace", "engine_trace", "report_index")
    if all("path" in r for r in rows):
        keys = tuple(rows[0])
    payload["comparable"] = [{**c, "path": r["path"], **{k: r[k] for k in keys if k in r}}
                             for r, c in zip(rows, comp)]
    return payload


def check_guard_baseline(payload, guard):
    """确认观察行的官方输入与本次对应身份一致，再返回可计分结果。"""
    return guard_results(payload, guard)
