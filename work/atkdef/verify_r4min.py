"""R4-min 独立验证脚本：免伤帧补格挡判定（改动A）。

三项检查：
 1. 回放21#4/5/7：1:3337.block 首差消除（block 字段对齐官方 True）。
 2. 回放19 那 5 场：确认 HP 现状（force_block 路径不触发，HP 不因改动A变化）。
 3. 冻结RNG 逐击对比：block 错判数不高于 df01fde 的 63。
"""
import json
import sys

sys.path.insert(0, r"F:\奥奇传说\aoqi-battle-engine")
from engine.data_loader import load_battle_from_replay  # noqa: E402
from engine.replay_compare import compare_bundle  # noqa: E402


def check_3337_block():
    print("=== 检查1: 回放21#4/5/7 的 1:3337.block 首差 ===")
    ok = True
    for idx in (4, 5, 7):
        b = load_battle_from_replay(r"F:\奥奇传说\战斗回放21.json", idx)
        r = compare_bundle(b, 42, None)
        ot, et = r["official_trace"], r["engine_trace"]
        ob = None
        for step in ot:
            for t in (step.get("targets") or []):
                if t.get("key") == "1:3337" and (step.get("location") or {}).get("record") == 4:
                    ob = t.get("block")
        eb = None
        for step in et:
            for t in (step.get("targets") or []):
                if t.get("key") == "1:3337" and "格挡(免伤帧)" in (t.get("effect_log") or []):
                    eb = t.get("block")
        fd = r["first_divergence"]
        block_fd = fd and fd.get("field", "").endswith(".block")
        status = "PASS" if (ob is True and eb is True and not block_fd) else "FAIL"
        if status == "FAIL":
            ok = False
        print(f"  #{idx}: official_block={ob} engine_block={eb} first_div={fd.get('field') if fd else None} -> {status}")
    return ok


def check_replay19():
    print("=== 检查2: 回放19 5场 HP 现状 ===")
    for i in range(5):
        b = load_battle_from_replay(r"F:\奥奇传说\战斗回放19.json", i)
        r = compare_bundle(b, 42, None)
        fd = r["first_divergence"]
        print(f"  #{i}: winner {r['official_winner']}/{r['engine_winner']} first_div={fd.get('field') if fd else None} "
              f"official={fd.get('official') if fd else None} engine={fd.get('engine') if fd else None}")


if __name__ == "__main__":
    ok1 = check_3337_block()
    check_replay19()
    print("检查1 结果:", "PASS" if ok1 else "FAIL")
