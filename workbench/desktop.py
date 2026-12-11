# -*- coding: utf-8 -*-
"""独立桌面应用入口：以无地址栏的桌面窗口启动工作台，关闭窗口即自动退出服务。"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser

ROOT = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from workbench.server import build_server  # noqa: E402


def _find_app_browser() -> str | None:
    """查找支持 --app 独立桌面窗口模式的本机 Chromium 内核浏览器。"""
    candidates = [
        shutil.which("msedge"),
        shutil.which("chrome"),
        os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("LocalAppData", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(os.environ.get("LocalAppData", ""), "Google", "Chrome", "Application", "chrome.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _run_tk_guard(url: str, *, open_browser: bool = True) -> None:
    """轻量 Tk 守护窗：防止浏览器转交后台进程时本地服务提前退出。"""
    import tkinter as tk

    if open_browser:
        webbrowser.open(url)
    root = tk.Tk()
    root.title("奥奇战斗工作台 · 服务守护")
    root.geometry("340x120")
    root.resizable(False, False)
    tk.Label(root, text=f"工作台运行中：{url}\n关闭此窗口即停止本地服务", pady=12).pack()
    tk.Button(root, text="打开界面", width=12, command=lambda: webbrowser.open(url)).pack(side="left", padx=24, pady=6)
    tk.Button(root, text="退出工作台", width=12, command=root.destroy).pack(side="right", padx=24, pady=6)
    root.mainloop()


def _show_error(msg: str) -> None:
    log_path = os.path.join(tempfile.gettempdir(), "aoqi_workbench.log")
    try:
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(msg)
    except OSError:
        pass
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("奥奇战斗工作台启动失败", f"{msg[:800]}\n\n完整日志：{log_path}")
        root.destroy()
    except Exception:
        pass


def main() -> int:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    try:
        httpd = build_server("127.0.0.1", 0, warm=True)
    except Exception:
        import traceback
        _show_error(traceback.format_exc())
        return 1
    port = httpd.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    srv_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    srv_thread.start()

    browser = _find_app_browser()
    profile_dir: str | None = None
    try:
        if browser:
            import time

            profile_dir = tempfile.mkdtemp(prefix="aoqi_wb_")
            t0 = time.monotonic()
            proc = subprocess.Popen(
                [
                    browser,
                    f"--app={url}",
                    "--new-window",
                    f"--user-data-dir={profile_dir}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--window-size=1460,920",
                ]
            )
            proc.wait()
            # Edge 若开启启动增强把窗口转交常驻进程，Popen 会秒退；此时切入 Tk 守护避免误杀服务
            if time.monotonic() - t0 < 5.0:
                _run_tk_guard(url, open_browser=False)
        else:
            _run_tk_guard(url, open_browser=True)
    except Exception:
        import traceback
        _show_error(traceback.format_exc())
        return 1
    finally:
        httpd.shutdown()
        httpd.server_close()
        if profile_dir:
            shutil.rmtree(profile_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
