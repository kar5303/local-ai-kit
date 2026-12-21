# -*- coding: utf-8 -*-
"""
AI 主管監控儀表板（本機網頁）
只用 Python 標準庫：不用 Docker、不用 pip、不用連網。

  python dashboard/serve.py           開啟儀表板（讀 board/ 與 logs/）
  python dashboard/serve.py --demo    用範例資料展示
  python dashboard/serve.py --port 8800 --no-browser

只綁定 127.0.0.1，公司其他電腦連不進來。
"""
import argparse
import json
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
import common  # noqa: E402

DEMO = False
OPT = HERE.parent / "optimizer"


def optimizer_state():
    """自動優化工程師的狀態：心跳、設定、專案與最近一次的原始數值。"""
    if not OPT.exists():
        return None
    cfg = {}
    try:
        cfg = json.loads((OPT / "config.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    hb = {}
    try:
        hb = json.loads((OPT / "state" / "heartbeat.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    projects = []
    for p in sorted((OPT / "projects").glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            projects.append({"name": p.stem, "error": f"設定檔格式錯誤：{e}"})
            continue
        base = {}
        try:
            base = json.loads((OPT / "state" / f"baseline_{p.stem}.json").read_text(encoding="utf-8"))
        except Exception:
            pass
        projects.append({
            "name": p.stem, "repo": d.get("repo", ""), "base_branch": d.get("base_branch", "main"),
            "gates": [{"name": g.get("name"), "type": g.get("type", "pass"), "better": g.get("better", "lower")}
                      for g in d.get("gates", [])],
            "missions": [{"id": m.get("id"), "title": m.get("title")} for m in d.get("missions", [])],
            "baseline": {"time": base.get("time"), "base": (base.get("base") or "")[:8],
                         "values": {k: {"ok": v.get("ok"), "value": v.get("value")}
                                    for k, v in (base.get("values") or {}).items()}},
        })
    return {"installed": (OPT / "config.json").exists(), "heartbeat": hb, "paused": (OPT / "PAUSE").exists(),
            "config": {k: cfg.get(k) for k in ("active_hours", "weekend_all_day", "max_runs_per_day",
                                               "interval_minutes", "max_attempts", "agent_timeout_minutes")},
            "projects": projects}


def build_state():
    cfg = common.load_config()
    if DEMO:
        import demo_data
        d = demo_data.build(common.this_week())
        tasks, goals, agents, runs, reports = d["tasks"], d["goals"], d["agents"], d["runs"], d["reports"]
        optimizer = d.get("optimizer")
    else:
        tasks = common.load_tasks()["tasks"]
        goals = common.load_goals()["goals"]
        agents = common.load_agents()["agents"]
        runs = common.load_runs()
        reports = []
        if common.REPORTS.exists():
            files = sorted(common.REPORTS.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
            for i, p in enumerate(files[:20]):
                item = {"name": p.name, "mtime": p.stat().st_mtime}
                if i < 3:
                    item["content"] = p.read_text(encoding="utf-8", errors="replace")
                reports.append(item)
        optimizer = optimizer_state()
    return {
        "generated": common.now_iso(),
        "demo": DEMO,
        "week": common.this_week(),
        "config": cfg,
        "agents": agents,
        "goals": goals,
        "tasks": tasks,
        "runs": runs[-1500:],
        "reports": reports,
        "optimizer": optimizer,
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # 不要洗版
        pass

    def send(self, code, body, ctype):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self.send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif path == "/api/state":
            try:
                body = json.dumps(build_state(), ensure_ascii=False)
                self.send(200, body, "application/json; charset=utf-8")
            except SystemExit as e:  # 看板檔案壞掉時把原因顯示在網頁上
                self.send(500, json.dumps({"error": str(e)}, ensure_ascii=False), "application/json; charset=utf-8")
        elif path == "/favicon.ico":
            self.send(204, b"", "image/x-icon")
        else:
            self.send(404, "not found", "text/plain; charset=utf-8")


def main():
    global DEMO
    common.setup_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--port", type=int)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    DEMO = a.demo
    port = a.port or common.load_config().get("dashboard_port", 8765)
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        raise SystemExit(f"[錯誤] 連接埠 {port} 已被使用。儀表板可能已經開著，或改用 --port 8800。")
    url = f"http://127.0.0.1:{port}/"
    print(f"AI 主管監控台：{url}{'（範例資料）' if DEMO else ''}")
    print("關閉：在這個視窗按 Ctrl+C")
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("已關閉。")


if __name__ == "__main__":
    main()
