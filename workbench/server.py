# -*- coding: utf-8 -*-
"""工作台本地 HTTP 服务（仅标准库）。

启动：
    python workbench/server.py                # 127.0.0.1:8765
    python workbench/server.py --port 9000 --open
    python tools/aoqi_cli.py serve --port 9000 --open

API（全部 JSON，GET 取数据 / POST 提交动作）：
    GET  /api/overview
    GET  /api/pets?q=&attr=&role=&only_handler=1&limit=
    GET  /api/replays
    GET  /api/replay?path=&report_index=
    GET  /api/compare?path=&report_index=&seed=&trial=
    POST /api/simulate          {lineup, seeds, trial, enemy_lineup|enemy_replay+enemy_report_index}
    POST /api/solve             {trial, enemy_lineup|enemy_replay, pool, exclude, iterations, time_limit, verify_seeds}
    GET  /api/solve?job_id=     → 状态与 Top-5
    POST /api/solve/cancel      {job_id}
    GET  /api/pool              默认可选精灵池
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

_BUNDLE_ROOT = getattr(sys, "_MEIPASS", None)
ROOT = _BUNDLE_ROOT or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

STATIC_DIR = os.path.join(_BUNDLE_ROOT, "workbench", "static") if _BUNDLE_ROOT else os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
DEFAULT_PORT = 8765
DEFAULT_HOST = "127.0.0.1"
MAX_BODY = 4 * 1024 * 1024


def _service():
    from workbench import service  # 延迟导入，保证 --help 快速返回

    return service


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


class WorkbenchHandler(BaseHTTPRequestHandler):
    server_version = "AoqiWorkbench/1.0"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------ 输出
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, data, code: int = 200) -> None:
        payload = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self._send(code, payload, "application/json; charset=utf-8")

    def _error(self, code: int, message: str) -> None:
        self._json({"ok": False, "error": message}, code)

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return {}
        if length <= 0:
            return {}
        if length > MAX_BODY:
            raise ValueError("请求体过大")
        raw = self.rfile.read(length)
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"JSON 解析失败: {exc}") from exc
        return data if isinstance(data, dict) else {"value": data}

    # ------------------------------------------------------------ 路由
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if path in ("/", "/index.html"):
                return self._static("index.html")
            if path.startswith("/static/"):
                return self._static(path[len("/static/"):])
            svc = _service()
            if path == "/api/overview":
                return self._json({"ok": True, **svc.overview()})
            if path == "/api/pets":
                q = {
                    "query": (qs.get("q") or [""])[0],
                    "attr": (qs.get("attr") or [""])[0],
                    "role": (qs.get("role") or [""])[0],
                    "only_handler": (qs.get("only_handler") or ["0"])[0] in ("1", "true", "yes"),
                    "limit": int((qs.get("limit") or ["400"])[0]),
                }
                return self._json({"ok": True, "pets": svc.list_pets(**q)})
            if path == "/api/replays":
                return self._json({"ok": True, "replays": svc.list_replays()})
            if path == "/api/replay":
                p = (qs.get("path") or [""])[0]
                if not p:
                    return self._error(400, "缺少 path")
                idx = int((qs.get("report_index") or ["0"])[0])
                return self._json({"ok": True, **svc.replay_detail(p, idx)})
            if path == "/api/compare":
                p = (qs.get("path") or [""])[0]
                if not p:
                    return self._error(400, "缺少 path")
                idx = int((qs.get("report_index") or ["0"])[0])
                seed_s = (qs.get("seed") or [""])[0]
                seed = int(seed_s) if seed_s.strip() else None
                trial = _as_bool((qs.get("trial") or [""])[0])
                return self._json({"ok": True, **svc.compare_replay(p, idx, seed, trial=trial)})
            if path == "/api/pool":
                return self._json({"ok": True, "pool": svc.suggest_pool(40)})
            if path == "/api/solve":
                job_id = (qs.get("job_id") or [""])[0]
                if not job_id:
                    return self._error(400, "缺少 job_id")
                return self._json(svc.solve_status(job_id))
            return self._error(404, f"未知路径 {path}")
        except FileNotFoundError as exc:
            return self._error(404, f"文件不存在: {exc}")
        except ValueError as exc:
            return self._error(400, str(exc))
        except Exception as exc:  # 服务端异常要带类型
            return self._error(500, f"{type(exc).__name__}: {exc}")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            svc = _service()
            body = self._body()
            if path == "/api/simulate":
                res = svc.simulate(
                    body.get("lineup") or [],
                    seeds=int(body.get("seeds") or 1),
                    base_seed=int(body.get("base_seed") or svc.DEFAULT_BASE_SEED),
                    enemy_lineup=body.get("enemy_lineup") or [],
                    enemy_replay=body.get("enemy_replay") or None,
                    enemy_report_index=body.get("enemy_report_index"),
                    detail_seed=body.get("detail_seed"),
                    trial=_as_bool(body.get("trial")),
                )
                return self._json({"ok": True, **res})
            if path == "/api/solve":
                res = svc.solve_start(
                    enemy_lineup=body.get("enemy_lineup") or [],
                    enemy_replay=body.get("enemy_replay") or None,
                    enemy_report_index=body.get("enemy_report_index"),
                    pool=body.get("pool") or [],
                    exclude=body.get("exclude") or [],
                    iterations=int(body.get("iterations") or 60),
                    time_limit=float(body.get("time_limit") or 120.0),
                    verify_seeds=int(body.get("verify_seeds") or 5),
                    search_seeds=int(body.get("search_seeds") or 2),
                    base_seed=int(body.get("base_seed") or svc.DEFAULT_BASE_SEED),
                    trial=_as_bool(body.get("trial")),
                )
                return self._json({"ok": True, **res})
            if path == "/api/solve/cancel":
                job_id = str(body.get("job_id") or "")
                if not job_id:
                    return self._error(400, "缺少 job_id")
                return self._json(svc.solve_cancel(job_id))
            return self._error(404, f"未知路径 {path}")
        except ValueError as exc:
            return self._error(400, str(exc))
        except Exception as exc:
            return self._error(500, f"{type(exc).__name__}: {exc}")

    # ------------------------------------------------------------ 静态
    def _static(self, rel: str) -> None:
        rel = rel.replace("\\", "/").lstrip("/")
        if ".." in rel.split("/"):
            return self._error(403, "非法路径")
        full = os.path.join(STATIC_DIR, *rel.split("/"))
        if not os.path.isfile(full):
            return self._error(404, f"静态文件不存在: {rel}")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        with open(full, "rb") as f:
            data = f.read()
        self._send(200, data, ctype)

    def log_message(self, fmt: str, *args) -> None:  # 静默访问日志
        if os.environ.get("AOQI_VERBOSE"):
            sys.stderr.write("[workbench] " + (fmt % args) + "\n")


def build_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, *, warm: bool = True):
    """构造 ThreadingHTTPServer。port=0 时由系统分配（便于单测）。"""
    httpd = ThreadingHTTPServer((host, int(port)), WorkbenchHandler)
    if warm:
        threading.Thread(target=_warmup, daemon=True).start()
    return httpd


def _warmup() -> None:
    try:
        _service().ensure_library()
    except Exception:
        pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="workbench/server.py",
        description="奥奇传说战斗引擎 · 本地可视化工作台（仅标准库）",
    )
    ap.add_argument("--host", default=DEFAULT_HOST, help="绑定地址，默认 127.0.0.1")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="端口，默认 8765")
    ap.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    args = ap.parse_args(argv)

    httpd = build_server(args.host, args.port)
    port = httpd.server_address[1]
    url = f"http://{args.host}:{port}/"
    sys.stderr.write(f"[workbench] 已启动 {url}\n")
    sys.stderr.flush()
    if args.open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        sys.stderr.write("\n[workbench] 收到 Ctrl+C，正在关闭\n")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
