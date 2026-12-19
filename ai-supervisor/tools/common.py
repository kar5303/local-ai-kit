# -*- coding: utf-8 -*-
"""共用函式：路徑、讀寫 JSON、檔案鎖、時間。只用 Python 標準庫。"""
import json
import os
import sys
import time
from datetime import datetime, date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # ai-supervisor/
BOARD = ROOT / "board"
LOGS = ROOT / "logs"
REPORTS = LOGS / "reports"
TASKS_FILE = BOARD / "tasks.json"
GOALS_FILE = BOARD / "goals.json"
AGENTS_FILE = BOARD / "agents.json"
CONFIG_FILE = BOARD / "config.json"
RUNS_FILE = LOGS / "runs.jsonl"
LOCK_FILE = BOARD / ".lock"

STATUSES = ["待辦", "進行中", "待驗收", "退回", "卡住", "完成", "取消"]
GOAL_STATUSES = ["進行中", "完成", "延後", "放棄"]

DEFAULT_CONFIG = {
    "stale_hours": 4,          # 進行中超過幾小時沒有紀錄 → 標示「可能卡住」
    "max_attempts": 3,         # 自動驗收失敗幾次 → 改成「卡住」等你處理
    "dashboard_port": 8765,
}


def setup_console():
    """Windows 終端機輸出中文不亂碼。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def now_iso():
    return datetime.now().replace(microsecond=0).isoformat()


def parse_iso(s):
    try:
        return datetime.fromisoformat(s)
    except Exception:
        return None


def this_week(d=None):
    d = d or date.today()
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except json.JSONDecodeError as e:
        raise SystemExit(f"[錯誤] {path} 格式壞了（第 {e.lineno} 行）。請用 git 還原或手動修正。")


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


class BoardLock:
    """簡單的檔案鎖：多個專員同時寫看板時，一次只讓一個寫。"""

    def __init__(self, timeout=30):
        self.timeout = timeout
        self.fd = None

    def __enter__(self):
        start = time.time()
        while True:
            try:
                self.fd = os.open(str(LOCK_FILE), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, str(os.getpid()).encode())
                return self
            except FileExistsError:
                # 超過 2 分鐘的鎖視為殘留，直接清掉
                try:
                    if time.time() - LOCK_FILE.stat().st_mtime > 120:
                        LOCK_FILE.unlink()
                        continue
                except FileNotFoundError:
                    continue
                if time.time() - start > self.timeout:
                    raise SystemExit("[錯誤] 看板被鎖住超過 30 秒。若沒有其他程式在跑，刪除 board/.lock 再試。")
                time.sleep(0.2)

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
        try:
            LOCK_FILE.unlink()
        except FileNotFoundError:
            pass


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    cfg.update(read_json(CONFIG_FILE, {}))
    return cfg


def load_tasks():
    return read_json(TASKS_FILE, {"tasks": []})


def load_goals():
    return read_json(GOALS_FILE, {"goals": []})


def load_agents():
    return read_json(AGENTS_FILE, {"agents": []})


def append_run(record):
    RUNS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(RUNS_FILE, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_runs(limit=None):
    runs = []
    try:
        with open(RUNS_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    runs.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except FileNotFoundError:
        pass
    return runs[-limit:] if limit else runs


def next_id(items, prefix):
    n = 0
    for it in items:
        try:
            n = max(n, int(str(it.get("id", "")).split("-")[1]))
        except (IndexError, ValueError):
            pass
    return f"{prefix}-{n + 1:03d}"


def find(items, item_id):
    item_id = item_id.strip().upper()
    for it in items:
        if it.get("id", "").upper() == item_id:
            return it
    return None


def resolve_path(p):
    """相對路徑以 ai-supervisor/ 為起點；絕對路徑（含 D:\\...）照用。"""
    p = os.path.expandvars(os.path.expanduser(p.strip().strip('"')))
    path = Path(p)
    return path if path.is_absolute() else (ROOT / path)
