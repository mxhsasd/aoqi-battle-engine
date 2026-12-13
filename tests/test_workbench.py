# -*- coding: utf-8 -*-
"""奥奇传说战斗引擎 · 本地可视化工作台 + 统一 CLI 验收。

覆盖：
  A. 服务层（workbench/service.py）：精灵库检索、战报加载对比、九宫格多 seed 模拟、
     求解任务启动与结果查询。
  B. HTTP API（workbench/server.py）：静态首页 200 + 全部 JSON 接口。
  C. CLI（tools/aoqi_cli.py）：--help 与四个子命令冒烟。

不依赖 Web 前端做断言，纯标准库 unittest。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from workbench import server as WB_SERVER
from workbench import service

REPLAY_DIRS = ("F:/奥奇传说/replays", "F:/奥奇传说", "C:/keqi/config64/brush")


def _first_replay():
    for d in REPLAY_DIRS:
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if name.startswith("战斗回放") and name.lower().endswith((".json", ".txt")):
                return os.path.join(d, name)
    return None


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _http_get(url: str):
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.status, resp.read(), resp.headers.get("Content-Type", "")


def _http_post(url: str, payload: dict):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.status, resp.read()


def _wait_job(job_id: str, timeout: float = 120) -> dict:
    deadline = time.time() + timeout
    st = {}
    while time.time() < deadline:
        st = service.solve_status(job_id)
        if st.get("status") in ("done", "error", "cancelled"):
            return st
        time.sleep(0.15)
    return st


class ServiceTests(unittest.TestCase):
    """A. 服务层。"""

    @classmethod
    def setUpClass(cls):
        service.ensure_library()

    # ------------------------------------------------ 精灵库检索
    def test_library_loaded_and_idempotent(self):
        before = len(service.PET_DB["pets"])
        service.ensure_library()
        self.assertEqual(len(service.PET_DB["pets"]), before)
        self.assertGreater(before, 100)
        self.assertTrue(service.CNAME_TO_RID)

    def test_list_pets_search_fields_and_cap(self):
        rows = service.list_pets(query="龙尊", limit=5)
        self.assertTrue(rows)
        self.assertLessEqual(len(rows), 5)
        for r in rows:
            self.assertIn("龙尊", r["name"])
            for key in ("name", "race_id", "attr", "role", "hp", "atk", "speed"):
                self.assertIn(key, r)

    def test_list_pets_miss_returns_empty(self):
        self.assertEqual(service.list_pets(query="这个名字肯定不存在XYZ"), [])

    def test_resolved_hero_skill_matches_replay_lineups(self):
        from tools.solve_challenge import check_hero_skill_condition

        pets = service._pets()
        replay1_lineup = [
            ("圣意解神·亦", (0, 0)),
            ("恒规秩序·龙尊", (0, 2)),
            ("至元御寰·极", (1, 0)),
            ("万血之冠·薇斯佩拉", (1, 2)),
            ("万灵神冕·究", (2, 1)),
            ("至高王者·龙尊", (2, 2)),
        ]
        replay_lineup_with_ares = [
            ("至高王者·龙尊", (0, 0)),
            ("万血之冠·薇斯佩拉", (0, 1)),
            ("万灵神冕·究", (0, 2)),
            ("至元御寰·极", (1, 0)),
            ("恒规秩序·龙尊", (1, 2)),
            ("天鹰守域·阿瑞斯", (2, 1)),
        ]

        self.assertIn("超级英雄", pets["万血之冠·薇斯佩拉"]["role"])
        self.assertIsNone(check_hero_skill_condition(replay1_lineup, pets))
        self.assertEqual(service._resolve_hero_skill_id(replay1_lineup, pets), 307605)
        self.assertEqual(service._resolve_hero_skill_id(replay_lineup_with_ares, pets), 307616)
        self.assertEqual(check_hero_skill_condition(replay_lineup_with_ares, pets), "天鹰守域·阿瑞斯")

    def test_default_pvp_enemy_matches_fixed_real_fixture(self):
        from engine.data_loader import load_battle_from_replay
        from tools.solve_pvp import DEFAULT_PVP_ENEMY_REPLAY, PVP_ENEMY_LINEUP

        expected = load_battle_from_replay(DEFAULT_PVP_ENEMY_REPLAY, trial=True)
        units, soul, speed, hero_skills = service._default_enemy(trial=True)

        self.assertEqual(len(units), len(expected.team1_units))
        self.assertEqual(sum(u.race_id == 7666 for u in units), 3)
        self.assertEqual(speed, expected.team1_speed)
        self.assertEqual(speed, 9280)
        self.assertEqual(hero_skills, {1: expected.hero_skills[1]})
        self.assertNotIn(0, hero_skills)
        self.assertEqual(hero_skills[1], 307605)
        self.assertTrue(any(u.race_id == 6877 for u in units))
        self.assertIn(("厨魂激燃·诺亚", (0, 2)), PVP_ENEMY_LINEUP)
        self.assertNotIn(("厨魂激燃·诺亚契约", (0, 2)), PVP_ENEMY_LINEUP)

    def test_list_pets_attr_filter(self):
        attrs = service.pet_facets()["attrs"]
        self.assertTrue(attrs)
        rows = service.list_pets(attr=attrs[0], limit=5)
        self.assertTrue(rows)
        self.assertTrue(all(r["attr"] == attrs[0] for r in rows))

    def test_suggest_pool(self):
        pool = service.suggest_pool(6)
        self.assertEqual(len(pool), 6)
        self.assertTrue(all(isinstance(n, str) and n for n in pool))

    # ------------------------------------------------ 战报加载与对比
    @unittest.skipUnless(_first_replay(), "本地无战报目录")
    def test_list_replays(self):
        items = service.list_replays()
        self.assertTrue(items)
        for it in items:
            for key in ("path", "name", "dir", "report_count"):
                self.assertIn(key, it)

    @unittest.skipUnless(_first_replay(), "本地无战报目录")
    def test_replay_detail(self):
        detail = service.replay_detail(_first_replay(), 0)
        self.assertEqual(len(detail["team0"]) + len(detail["team1"]) > 0, True)
        for u in detail["team0"] + detail["team1"]:
            for key in ("uid", "name", "race_id", "x", "y", "hp_max", "vigour"):
                self.assertIn(key, u)

    @unittest.skipUnless(_first_replay(), "本地无战报目录")
    def test_compare_replay_structure(self):
        res = service.compare_replay(_first_replay(), 0, 42)
        self.assertIn("winner_matches", res)
        self.assertIsInstance(res["timeline"], list)
        self.assertEqual(set(res["action_count"]), {"official", "engine"})
        for row in res["timeline"]:
            self.assertIn("divergent", row)
            self.assertIn("official", row)
            self.assertIn("engine", row)

    # ------------------------------------------------ 九宫格模拟
    def test_simulate_rejects_empty(self):
        with self.assertRaises(ValueError):
            service.simulate([], seeds=1)

    def test_normalize_lineup_dedupes(self):
        raw = [
            {"name": "恒规秩序·龙尊", "x": 0, "y": 0},
            {"name": "恒规秩序·龙尊", "x": 1, "y": 0},   # 重复精灵
            {"name": "万灵神冕·究", "x": 0, "y": 0},     # 重复格位
            {"name": "不存在XYZ", "x": 2, "y": 2},       # 不在库
            {"name": "万灵神冕·究", "x": 5, "y": 5},     # 越界
        ]
        self.assertEqual(len(service._normalize_lineup(raw)), 1)

    def test_coordinates_follow_engine_x_front_back_y_lanes(self):
        fixture = os.path.join(ROOT, "tests", "fixtures", "trial_zhengyi_duola.json")
        with open(fixture, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        pet = raw["reports"][0]["or"]["team"][0]["players"][0]["cts"][0]
        pet["x"], pet["y"] = 2, 1
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as fh:
            json.dump(raw, fh, ensure_ascii=False)
            path = fh.name
        try:
            bundle = service.load_battle_from_replay(path)
        finally:
            os.unlink(path)
        unit = next(u for u in bundle.team0_units if u.uid == int(pet["id"]))
        self.assertEqual((unit.x, unit.y), (1, 2))
        payload = service._grid_payload([unit], 0)[0]
        self.assertEqual((payload["x"], payload["y"]), (1, 2))

    def test_trial_mode_is_forwarded_to_both_simulated_lineups(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        player = SimpleNamespace(uid=1, team_id=0, envoy_owner_uid=None, vigour=0, hp=100, race_id=1, name="P")
        enemy = SimpleNamespace(uid=2, team_id=0, envoy_owner_uid=None, vigour=0, hp=100, race_id=2, name="E")
        calls = []

        def build_side(*args, **kwargs):
            calls.append(kwargs["use_swf_trial"])
            return ([player] if len(calls) == 1 else [enemy], None)

        with patch.object(service, "build_player_side", side_effect=build_side), \
                patch.object(service, "_apply_verified_multipliers"), \
                patch.object(service, "BattleEngine") as engine_type:
            engine_type.return_value.run.return_value = SimpleNamespace(
                winner=0, big_rounds_played=1, first_team=0, steps=[]
            )
            result = service._play_one(
                [("P", (0, 0))], 42, None, None,
                enemy_lineup=[("E", (2, 2))], trial=True,
            )
            self.assertEqual(calls, [True, True])
            self.assertEqual((player.vigour, enemy.vigour), (0, 0))
            calls.clear()
            service._play_one(
                [("P", (0, 0))], 42, None, None,
                enemy_lineup=[("E", (2, 2))], trial=False,
            )
        self.assertEqual(calls, [False, False])
        self.assertEqual(result["winner"], 0)

    def test_lineup_builders_keep_order_spirit_before_body_with_zero_vigour(self):
        from tools.solve_challenge import build_player_side
        from tools.solve_pvp import build_pvp_enemy_side

        lineup = [("恒规秩序·龙尊", (1, 0))]
        for trial in (False, True):
            with self.subTest(trial=trial):
                player, _ = build_player_side(
                    lineup, service._pets(), service.CNAME_TO_RID,
                    full_stars=True, use_swf_trial=trial,
                )
                enemy, _, _ = service._build_enemy_from_lineup(lineup, trial=trial)
                default, _ = build_pvp_enemy_side(
                    service._pets(), service.CNAME_TO_RID, use_swf_trial=trial,
                )
                for units in (player, enemy, default):
                    pair = [u for u in units if u.race_id in (7355, 7356)]
                    self.assertEqual([u.race_id for u in pair], [7356, 7355])
                    self.assertEqual([u.vigour for u in pair], [0, 130])
                    self.assertEqual((pair[0].x, pair[0].y), (pair[1].x, pair[1].y))
                    self.assertFalse(pair[0].is_envoy)

    def test_cli_and_workbench_expose_trial_and_front_back_orientation(self):
        from tools.aoqi_cli import _fmt_grid, build_parser

        parsed = build_parser().parse_args(["sim", "--lineup", "P@0,0", "--trial"])
        self.assertTrue(parsed.trial)
        grid = _fmt_grid([
            {"name": "FRONT", "x": 0, "y": 0},
            {"name": "BACK", "x": 2, "y": 0},
        ], mirror_x=True)
        self.assertIn("后排(x=2) | 中排(x=1) | 前排(x=0)", grid)
        self.assertLess(grid.index("BACK"), grid.index("FRONT"))
        html_path = os.path.join(ROOT, "workbench", "static", "index.html")
        js_path = os.path.join(ROOT, "workbench", "static", "app.js")
        with open(html_path, "r", encoding="utf-8") as fh:
            html = fh.read()
        with open(js_path, "r", encoding="utf-8") as fh:
            js = fh.read()
        self.assertIn('id="trial-mode"', html)
        self.assertIn('class="grid mirrored" id="s0"', html)
        self.assertIn('class="grid" id="s1"', html)
        self.assertIn('class="axis-head compact"><span></span><span>前排 x=0</span>', html)
        self.assertEqual(html.count("中 y=1"), 5)
        self.assertEqual(html.count("下 y=2"), 5)
        self.assertIn("trial: $('#trial-mode').checked", js)
        self.assertIn("trial=${trial}", js)

    def test_simulate_accepts_dict_and_tuple(self):
        a = service.simulate([{"name": "恒规秩序·龙尊", "x": 1, "y": 1}], seeds=1, base_seed=7)
        b = service.simulate([["恒规秩序·龙尊", 1, 1]], seeds=1, base_seed=7)
        self.assertEqual(a["games"][0]["winner"], b["games"][0]["winner"])
        self.assertEqual(a["games"][0]["rounds"], b["games"][0]["rounds"])

    def test_simulate_single_seed_detail(self):
        res = service.simulate([{"name": "恒规秩序·龙尊", "x": 1, "y": 1}], seeds=1, base_seed=42)
        self.assertEqual(len(res["games"]), 1)
        self.assertIn(res["games"][0]["winner"], (0, 1, -1))
        self.assertIsNotNone(res["detail"])
        log = res["detail"]["log"]
        self.assertTrue(log)
        for st in log:
            for key in ("big_round", "team_id", "actor_name", "skill_id", "hits"):
                self.assertIn(key, st)

    def test_simulate_multi_seed(self):
        res = service.simulate([{"name": "恒规秩序·龙尊", "x": 1, "y": 1}], seeds=3, base_seed=42)
        self.assertEqual(len(res["games"]), 3)
        self.assertEqual(len({g["seed"] for g in res["games"]}), 3)
        self.assertEqual(res["wins"] + res["losses"], 3)
        self.assertTrue(res["detail"] and res["detail"]["log"])

    def test_simulate_with_explicit_enemy_lineup(self):
        res = service.simulate(
            [{"name": "恒规秩序·龙尊", "x": 1, "y": 1}],
            seeds=1,
            enemy_lineup=[{"name": "万血之冠·薇斯佩拉", "x": 0, "y": 0}],
        )
        self.assertEqual(res["enemy_source"], "lineup")
        self.assertIn(res["games"][0]["winner"], (0, 1, -1))

    # ------------------------------------------------ 求解任务
    def test_solve_status_unknown(self):
        res = service.solve_status("no-such-job")
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"], "job_not_found")

    def test_solve_top_never_uses_more_than_two_awakened_longzun(self):
        from unittest.mock import patch
        from engine.runner import LONGZUN_AWAKENING_FP

        pets = service._pets()
        awakeners = [cn for cn in LONGZUN_AWAKENING_FP if cn in pets][:3]
        others = [cn for cn in pets if cn not in LONGZUN_AWAKENING_FP][:4]
        self.assertEqual(len(awakeners), 3)
        pool = awakeners + others
        job_id = service._job_new(
            {
                "enemy_lineup": [],
                "enemy_replay": None,
                "enemy_report_index": None,
                "pool": pool,
                "exclude": [],
                "iterations": 40,
                "time_limit": 30.0,
                "verify_seeds": 1,
                "search_seeds": 1,
                "base_seed": 42,
                "trial": False,
            }
        )
        try:
            with patch.object(
                service,
                "_play_one",
                return_value={"winner": 0, "team1_hp_left": 1000, "team1_alive": 1},
            ):
                service._solve_worker(job_id)
            result = service.solve_status(job_id)
            self.assertEqual(result["status"], "done", result)
            self.assertGreater(result["evaluated"], 0)
            self.assertTrue(result["top"])
            for candidate in result["top"]:
                self.assertLessEqual(
                    sum(unit["name"] in LONGZUN_AWAKENING_FP for unit in candidate["lineup"]),
                    2,
                )
        finally:
            with service._JOB_LOCK:
                service._JOBS.pop(job_id, None)

    def test_solve_cancel_unknown(self):
        self.assertFalse(service.solve_cancel("nope")["ok"])

    def test_solve_job_lifecycle(self):
        start = service.solve_start(
            pool=service.suggest_pool(8),
            iterations=2,
            time_limit=30.0,
            verify_seeds=1,
            search_seeds=1,
        )
        self.assertTrue(start["job_id"])
        st = _wait_job(start["job_id"])
        self.assertEqual(st.get("status"), "done", st)
        self.assertGreaterEqual(st["evaluated"], 1)
        self.assertLessEqual(len(st["top"]), 5)

    def test_solve_returns_verified_top5(self):
        """回归：候选必须能被真实复现 —— verify 局数>0 且无异常。"""
        start = service.solve_start(
            pool=service.suggest_pool(10),
            iterations=4,
            time_limit=60.0,
            verify_seeds=2,
            search_seeds=1,
        )
        st = _wait_job(start["job_id"])
        self.assertEqual(st.get("status"), "done", st)
        self.assertTrue(st["top"], "搜索应当至少产出一条候选")
        for cand in st["top"]:
            self.assertIn("lineup", cand)
            self.assertIn("verify_win_rate", cand)
            self.assertGreater(cand["verify_games"], 0)
            self.assertEqual(cand.get("verify_errors", 0), 0, cand)
            self.assertGreaterEqual(len(cand["lineup"]), 1)

    # ------------------------------------------------ 顶层面板
    def test_overview_shape(self):
        ov = service.overview()
        self.assertGreater(ov["pet_count"], 100)
        self.assertEqual(len(ov["default_enemy"]), 7)
        self.assertEqual(len(ov["slots"]), 9)


class HttpApiTests(unittest.TestCase):
    """B. HTTP API（临时端口）。"""

    @classmethod
    def setUpClass(cls):
        cls.port = _free_port()
        cls.httpd = WB_SERVER.build_server("127.0.0.1", cls.port, warm=False)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.port}"
        for _ in range(120):
            try:
                _http_get(cls.base + "/api/overview")
                return
            except Exception:
                time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)

    def test_index_html(self):
        req = urllib.request.Request(self.base + "/")
        with urllib.request.urlopen(req, timeout=30) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("text/html", resp.headers.get("Content-Type", ""))
            self.assertIn("奥奇传说", resp.read().decode("utf-8"))

    def test_static_js(self):
        status, body, ctype = _http_get(self.base + "/static/app.js")
        self.assertEqual(status, 200)
        self.assertIn("javascript", ctype)
        self.assertIn(b"function init", body)

    def test_api_overview(self):
        status, body, _ = _http_get(self.base + "/api/overview")
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertGreater(data["pet_count"], 100)

    def test_api_pets(self):
        q = urllib.parse.urlencode({"q": "龙尊", "limit": 5})
        status, body, _ = _http_get(self.base + "/api/pets?" + q)
        data = json.loads(body.decode("utf-8"))
        self.assertTrue(data["ok"])
        self.assertTrue(1 <= len(data["pets"]) <= 5)

    def test_api_replays(self):
        status, body, _ = _http_get(self.base + "/api/replays")
        data = json.loads(body.decode("utf-8"))
        self.assertTrue(data["ok"])
        self.assertIsInstance(data["replays"], list)

    def test_api_pool(self):
        status, body, _ = _http_get(self.base + "/api/pool")
        data = json.loads(body.decode("utf-8"))
        self.assertTrue(data["ok"])
        self.assertTrue(data["pool"])

    def test_api_simulate(self):
        status, body = _http_post(
            self.base + "/api/simulate",
            {"lineup": [{"name": "恒规秩序·龙尊", "x": 1, "y": 1}], "seeds": 2, "trial": True},
        )
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(len(data["games"]), 2)
        self.assertTrue(data["trial"])

    def test_api_simulate_rejects_empty(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            _http_post(self.base + "/api/simulate", {"lineup": []})
        self.assertIn(ctx.exception.code, (400, 500))

    def test_api_solve_flow(self):
        status, body = _http_post(
            self.base + "/api/solve",
            {
                "pool": service.suggest_pool(6),
                "iterations": 2,
                "time_limit": 30,
                "verify_seeds": 1,
                "search_seeds": 1,
                "trial": True,
            },
        )
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(status, 200)
        job_id = data["job_id"]
        deadline = time.time() + 90
        st = {}
        while time.time() < deadline:
            _, b2, _ = _http_get(self.base + "/api/solve?job_id=" + job_id)
            st = json.loads(b2.decode("utf-8"))
            if st.get("status") in ("done", "error", "cancelled"):
                break
            time.sleep(0.2)
        self.assertEqual(st.get("status"), "done", st)
        self.assertTrue(st.get("trial"))
        self.assertLessEqual(len(st.get("top") or []), 5)

    def test_api_solve_cancel(self):
        status, body = _http_post(self.base + "/api/solve/cancel", {"job_id": "nope"})
        data = json.loads(body.decode("utf-8"))
        self.assertFalse(data["ok"])

    def test_api_errors_have_status(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            _http_get(self.base + "/api/compare")
        self.assertEqual(ctx.exception.code, 400)
        with self.assertRaises(urllib.error.HTTPError) as ctx2:
            _http_get(self.base + "/api/nope")
        self.assertEqual(ctx2.exception.code, 404)
        with self.assertRaises(urllib.error.HTTPError) as ctx3:
            _http_get(self.base + "/static/../service.py")
        self.assertIn(ctx3.exception.code, (403, 404))

    @unittest.skipUnless(_first_replay(), "本地无战报目录")
    def test_api_compare_and_replay(self):
        path = _first_replay()
        q = urllib.parse.urlencode({"path": path, "report_index": 0, "seed": 42})
        status, body, _ = _http_get(self.base + "/api/compare?" + q)
        data = json.loads(body.decode("utf-8"))
        self.assertTrue(data["ok"])
        self.assertIn("timeline", data)
        status, body, _ = _http_get(
            self.base + "/api/replay?" + urllib.parse.urlencode({"path": path, "report_index": 0})
        )
        self.assertTrue(json.loads(body.decode("utf-8"))["ok"])


class CliTests(unittest.TestCase):
    """C. CLI 子命令。"""

    CLI = os.path.join(ROOT, "tools", "aoqi_cli.py")

    def _run(self, args, timeout=240):
        return subprocess.run(
            [sys.executable, "-B", self.CLI, *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )

    def test_help_lists_all_subcommands(self):
        out = self._run(["--help"])
        self.assertEqual(out.returncode, 0, out.stderr)
        for sub in ("serve", "compare", "sim", "solve"):
            self.assertIn(sub, out.stdout)

    def test_subcommand_help(self):
        for sub in ("serve", "compare", "sim", "solve"):
            out = self._run([sub, "--help"])
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("usage", out.stdout.lower())

    def test_sim_smoke(self):
        out = self._run(["sim", "--lineup", "恒规秩序·龙尊@1,1", "--seeds", "1", "--trial"])
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("胜率", out.stdout)
        self.assertIn("面板: 官方试用", out.stdout)
        self.assertIn("恒规秩序·龙尊", out.stdout)

    def test_sim_rejects_empty_lineup(self):
        self.assertNotEqual(self._run(["sim", "--lineup"]).returncode, 0)

    def test_solve_smoke(self):
        out = self._run(
            ["solve", "--iterations", "2", "--time-limit", "30",
             "--verify-seeds", "1", "--search-seeds", "1"]
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("Top-", out.stdout)

    @unittest.skipUnless(_first_replay(), "本地无战报目录")
    def test_compare_smoke(self):
        out = self._run(["compare", "--replay", _first_replay(), "--index", "0", "--head", "3"])
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("首个分叉", out.stdout)


class TestWorkbenchFairnessAndLegality(unittest.TestCase):
    def test_play_one_uses_fair_stats_against_replay_and_symmetric_for_custom_enemy(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        player = SimpleNamespace(uid=1, team_id=0, envoy_owner_uid=None, vigour=0, hp=100, race_id=1, name="P")
        enemy = SimpleNamespace(uid=2, team_id=0, envoy_owner_uid=None, vigour=0, hp=100, race_id=2, name="E")
        calls = []

        def fake_build(*args, **kwargs):
            calls.append((kwargs["full_stars"], kwargs["bogaqiu_book"], kwargs["use_swf_trial"]))
            return ([player] if len(calls) % 2 == 1 else [enemy], None)

        with patch.object(service, "build_player_side", side_effect=fake_build), \
                patch.object(service, "_apply_verified_multipliers"), \
                patch.object(service, "_default_enemy", return_value=([enemy], None, 9000.0)), \
                patch.object(service, "_apply_trial_rules"), \
                patch.object(service, "BattleEngine") as engine_type:
            engine_type.return_value.run.return_value = SimpleNamespace(
                winner=0, big_rounds_played=1, first_team=0, steps=[]
            )
            # 对抗回放敌方（enemy_lineup=None）：无论 trial=False 或 True，均应关闭 full_stars/book
            service._play_one([("P", (0, 0))], 42, None, None, enemy_lineup=None, trial=False)
            service._play_one([("P", (0, 0))], 42, None, None, enemy_lineup=None, trial=True)
            self.assertEqual(calls, [(False, None, False), (False, None, True)])

            # 对抗自定义敌方（enemy_lineup 非空）：双方 full_stars 对称一致
            calls.clear()
            service._play_one([("P", (0, 0))], 42, None, None, enemy_lineup=[("E", (2, 2))], trial=False)
            self.assertEqual(calls[0][0], calls[1][0])
            self.assertTrue(calls[0][0])

            calls.clear()
            service._play_one([("P", (0, 0))], 42, None, None, enemy_lineup=[("E", (2, 2))], trial=True)
            self.assertEqual(calls[0][0], calls[1][0])
            self.assertFalse(calls[0][0])

    def test_longzun_awakening_and_resonator_legality_helpers(self):
        service.ensure_library()
        pets = service._pets()
        for name in (
            "星宙超神·龙尊",
            "断界终湮·路因加德",
            "无尽天命·我自不休",
            "初启神源·斐希司",
            "恒规秩序·龙尊",
            "至高王者·龙尊",
        ):
            self.assertTrue(service._is_longzun_awakening(name), name)
        self.assertFalse(service._is_longzun_awakening("万血之冠·薇斯佩拉"))

        for name in ("造化凝时·弥娅", "万灵神冕·究", "业炎虚无·伏妖"):
            self.assertTrue(service._is_resonator(name, pets), name)
        self.assertFalse(service._is_resonator("万血之冠·薇斯佩拉", pets))


if __name__ == "__main__":
    unittest.main()
