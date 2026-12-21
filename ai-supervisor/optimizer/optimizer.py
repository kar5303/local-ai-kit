# -*- coding: utf-8 -*-
"""
自動優化工程師（24 小時循環）
=============================
每一輪：
  1. 從看板拿一個 optimizer 任務（沒有就從專案設定的「常駐任務 missions」產生一個）
  2. 在你的 git 專案開一個獨立的工作副本（git worktree）＋ branch：auto/T-xxx
  3. 先在原始程式上跑一次所有驗證關卡（gates）→ 得到「改之前」的數字
  4. 叫本機 AI（OpenCode + Strata）照任務修改
  5. 檢查修改範圍、修改量，再跑一次所有關卡 → 跟「改之前」比較
  6. 全部通過 → commit 到 auto/T-xxx，任務變「待驗收」等你合併
     沒通過   → 丟掉這次修改（patch 留在 logs 供查看），把失敗原因交給下一輪重做；
               失敗 3 次 → 「卡住」等你處理
你的 main branch 永遠不會被 AI 動到；要不要合併由你決定。

指令（在 ai-supervisor 資料夾執行）：
  python optimizer/optimizer.py init                 第一次設定
  python optimizer/optimizer.py demo                 建立示範專案（先試跑用）
  python optimizer/optimizer.py baseline demo        只跑驗證關卡，不叫 AI（設定好專案後先跑這個）
  python optimizer/optimizer.py add --project demo --title "..." [--mission speed]
  python optimizer/optimizer.py run-once             跑一輪
  python optimizer/optimizer.py loop                 一直循環（START_OPTIMIZER.bat 就是這個）
  python optimizer/optimizer.py status               目前狀態
  python optimizer/optimizer.py projects             列出專案與驗證關卡
  python optimizer/optimizer.py show T-012           看某個任務的驗證結果與修改內容
  python optimizer/optimizer.py accept T-012 [--merge]   接受（--merge 會幫你合併進 main）
  python optimizer/optimizer.py reject T-012 --reason "..."
  python optimizer/optimizer.py pause / resume
"""
import argparse
import fnmatch
import hashlib
import json
import os
import shutil
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
sys.path.insert(0, str(HERE))
import common  # noqa: E402
from common import (  # noqa: E402
    AGENTS_FILE, TASKS_FILE, BoardLock, append_run, find, load_agents, load_runs, load_tasks,
    next_id, now_iso, parse_iso, read_json, setup_console, write_json,
)
import gates as G  # noqa: E402

PROJECTS = HERE / "projects"
STATE = HERE / "state"
WORK = HERE / "work"
CFG_FILE = HERE / "config.json"
HEARTBEAT = STATE / "heartbeat.json"
MISSION_STATE = STATE / "missions.json"
PAUSE_FILE = HERE / "PAUSE"
AGENT_DIR = HERE / "opencode"          # OPENCODE_CONFIG_DIR：裡面的 agents/optimizer.md 是給 AI 的規則
LOGROOT = common.LOGS / "optimizer"
AGENT_KEY = "optimizer"
AGENT_ENTRY = {"key": AGENT_KEY, "name": "自動優化", "role": "24 小時改程式，程式驗證通過才交件"}

DEFAULT_CFG = {
    "interval_minutes": 15,          # 沒事做時隔多久再檢查一次
    "pause_between_tasks_s": 60,     # 兩個任務之間休息幾秒
    "active_hours": "18:00-08:00",   # 平日幾點到幾點可以跑（GPU 讓給你白天用）；全天請填 "00:00-24:00"
    "weekend_all_day": True,         # 週六日全天跑
    "max_runs_per_day": 40,          # 一天最多叫 AI 幾次
    "agent_timeout_minutes": 60,     # AI 一次最多做幾分鐘
    "gate_timeout_minutes": 30,      # 每個驗證指令最多跑幾分鐘
    "max_attempts": 3,               # 同一任務失敗幾次 → 卡住
    "mission_cooldown_hours": 24,    # 常駐任務卡住後，休息多久再產生新的
    "opencode_cmd": "opencode",      # 找不到時填完整路徑，例 C:\\Users\\you\\AppData\\Roaming\\npm\\opencode.cmd
    "model": "",                     # 空白 = 用 OpenCode 預設模型（Strata）；例 strata/qwen4-27b
    "opencode_env": {"OPENCODE_DISABLE_AUTOUPDATE": "1", "OPENCODE_DISABLE_MODELS_FETCH": "1"},
}

DEFAULT_JUNK = ["__pycache__/*", "*/__pycache__/*", "*.pyc", ".pytest_cache/*", ".mypy_cache/*",
                ".ruff_cache/*", "*.egg-info/*", ".opencode/*"]


# ================================================================ 小工具
def cfg():
    c = dict(DEFAULT_CFG)
    c.update(read_json(CFG_FILE, {}))
    return c


def say(msg):
    print(f"[{datetime.now():%m-%d %H:%M:%S}] {msg}", flush=True)


def git(repo, *args, timeout=300, check=True):
    rc, out, _ = G.run_cmd(["git", "-c", "core.quotepath=off", *args], repo, timeout, shell=False)
    if check and rc != 0:
        raise RuntimeError(f"git {' '.join(args)} 失敗：{out.strip()[-300:]}")
    return out


def load_project(name):
    p = PROJECTS / f"{name}.json"
    if not p.exists():
        names = [x.stem for x in PROJECTS.glob("*.json")]
        raise SystemExit(f"[錯誤] 找不到專案設定 {p}。已有：{'、'.join(names) or '（沒有）'}")
    proj = read_json(p, {})
    proj.setdefault("name", name)
    for k in ("repo", "gates"):
        if not proj.get(k):
            raise SystemExit(f"[錯誤] {p.name} 缺少「{k}」")
    proj["repo"] = str(common.resolve_path(proj["repo"]))
    proj.setdefault("base_branch", "main")
    proj.setdefault("allowed_paths", [])
    proj.setdefault("protected_paths", [])
    proj.setdefault("max_changed_files", 5)
    proj.setdefault("max_changed_lines", 200)
    proj.setdefault("missions", [])
    names = [g["name"] for g in proj["gates"]]
    if len(set(names)) != len(names):
        raise SystemExit(f"[錯誤] {p.name} 的 gates 名稱重複")
    return proj


def all_projects():
    out = []
    for p in sorted(PROJECTS.glob("*.json")):
        try:
            out.append(load_project(p.stem))
        except SystemExit as e:
            say(str(e))
    return out


def ensure_agent_registered():
    with BoardLock():
        data = load_agents()
        if not data.get("agents"):
            return  # 看板還沒 init；init 時會處理
        if not any(a.get("key") == AGENT_KEY for a in data["agents"]):
            data["agents"].append(dict(AGENT_ENTRY))
            write_json(AGENTS_FILE, data)


def heartbeat(phase, **kw):
    STATE.mkdir(parents=True, exist_ok=True)
    rec = {"time": now_iso(), "pid": os.getpid(), "phase": phase}
    rec.update(kw)
    write_json(HEARTBEAT, rec)


def log_run(task_id, event, status, summary, **extra):
    rec = {"time": now_iso(), "agent": AGENT_KEY, "task": task_id, "event": event, "status": status,
           "summary": summary}
    rec.update(extra)
    append_run(rec)


def match_any(path, patterns):
    for pat in patterns:
        pat = pat.replace("\\", "/")
        if pat.endswith("/"):
            if path.startswith(pat):
                return True
        elif fnmatch.fnmatch(path, pat) or path == pat:
            return True
    return False


def in_active_hours(c, now=None):
    now = now or datetime.now()
    if c.get("weekend_all_day") and now.weekday() >= 5:
        return True
    try:
        a, b = c.get("active_hours", "00:00-24:00").split("-")
        to_min = lambda s: int(s.split(":")[0]) * 60 + int(s.split(":")[1])  # noqa: E731
        s, e, m = to_min(a), to_min(b), now.hour * 60 + now.minute
    except Exception:
        return True
    if s == e or (s == 0 and e >= 1440):
        return True
    return s <= m < e if s < e else (m >= s or m < e)


def runs_today():
    today = datetime.now().date().isoformat()
    return sum(1 for r in load_runs() if r.get("agent") == AGENT_KEY and r.get("event") == "start"
               and r.get("time", "")[:10] == today)


# ================================================================ 任務
def gate_checks(proj):
    return ["gate|修改範圍", "gate|修改量"] + [f"gate|{g['name']}" for g in proj["gates"]]


def acceptance_text(proj, opt):
    out = []
    for g in proj["gates"]:
        req = opt.get("min_improve_pct") if g["name"] == opt.get("goal_gate") else None
        out.append(f"{g['name']}：{G.describe_rule(g, req)}")
    out.append(f"只改允許的路徑，最多 {proj['max_changed_files']} 個檔案、{proj['max_changed_lines']} 行")
    return out


def create_task(proj, title, detail="", mission=None, goal_gate=None, min_improve=None, allow=None,
                protect=None, priority="中", goal=None, by="supervisor"):
    if goal_gate and goal_gate not in [g["name"] for g in proj["gates"]]:
        raise SystemExit(f"[錯誤] 專案 {proj['name']} 沒有叫「{goal_gate}」的驗證關卡")
    opt = {"project": proj["name"], "mission": mission, "goal_gate": goal_gate,
           "min_improve_pct": min_improve, "allow": allow or [], "protect": protect or [],
           "branch": None, "base_commit": None, "last_feedback": None, "runs": []}
    with BoardLock():
        data = load_tasks()
        tid = next_id(data["tasks"], "T")
        task = {
            "id": tid, "title": title, "detail": detail, "agent": AGENT_KEY,
            "goal": goal.upper() if goal else None, "parent": None, "priority": priority, "due": None,
            "status": "待辦", "acceptance": acceptance_text(proj, opt), "checks": gate_checks(proj),
            "review": True, "attempts": 0, "outputs": [], "created": now_iso(), "updated": now_iso(),
            "started": None, "finished": None, "notes": [], "optimizer": opt,
        }
        data["tasks"].append(task)
        write_json(TASKS_FILE, data)
    log_run(tid, "assign", "info", f"[{proj['name']}] {title}", project=proj["name"], by=by)
    return tid


def update_task(tid, fn):
    with BoardLock():
        data = load_tasks()
        t = find(data["tasks"], tid)
        fn(t)
        t["updated"] = now_iso()
        write_json(TASKS_FILE, data)
        return t


def open_tasks():
    return [t for t in load_tasks()["tasks"] if t.get("agent") == AGENT_KEY]


def pick_task(c):
    """先拿看板上的 optimizer 任務（待辦／退回），沒有就從常駐任務產生一個。"""
    pr = {"高": 0, "中": 1, "低": 2}
    queue = [t for t in open_tasks() if t["status"] in ("待辦", "退回")]
    queue.sort(key=lambda t: (pr.get(t.get("priority"), 1), t["created"]))
    if queue:
        return queue[0]["id"]
    ms = read_json(MISSION_STATE, {})
    now = datetime.now()
    tasks = open_tasks()
    candidates = []
    for proj in all_projects():
        for m in proj.get("missions", []):
            key = f"{proj['name']}/{m['id']}"
            st = ms.get(key, {})
            cd = parse_iso(st.get("cooldown_until") or "")
            if cd and cd > now:
                continue
            # 同一個常駐任務還有沒處理完的（等你合併、進行中）就不再產生，避免堆一堆 branch
            busy = [t for t in tasks if (t.get("optimizer") or {}).get("project") == proj["name"]
                    and (t.get("optimizer") or {}).get("mission") == m["id"]
                    and t["status"] not in ("完成", "取消", "卡住")]
            if busy:
                continue
            candidates.append((st.get("last_created", ""), proj, m, key))
    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0])
    _, proj, m, key = candidates[0]
    tid = create_task(proj, m.get("title", m["id"]), detail=m.get("prompt", ""), mission=m["id"],
                      goal_gate=m.get("goal_gate"), min_improve=m.get("min_improve_pct"),
                      allow=m.get("allow"), protect=m.get("protect"), priority=m.get("priority", "低"),
                      by=AGENT_KEY)
    ms.setdefault(key, {})["last_created"] = now_iso()
    write_json(MISSION_STATE, ms)
    return tid


def mission_cooldown(task, c):
    opt = task.get("optimizer") or {}
    if not opt.get("mission"):
        return
    ms = read_json(MISSION_STATE, {})
    key = f"{opt['project']}/{opt['mission']}"
    ms.setdefault(key, {})["cooldown_until"] = (datetime.now() + timedelta(
        hours=c["mission_cooldown_hours"])).replace(microsecond=0).isoformat()
    write_json(MISSION_STATE, ms)


# ================================================================ git 工作副本
def prepare_worktree(proj, tid):
    repo = proj["repo"]
    if not Path(repo, ".git").exists():
        raise RuntimeError(f"{repo} 不是 git 專案（裡面沒有 .git）")
    base = git(repo, "rev-parse", "--verify", proj["base_branch"] + "^{commit}").strip()
    wt_root = Path(proj.get("work_dir") or (WORK / proj["name"]))
    wt = wt_root / tid
    remove_worktree(repo, wt)
    wt_root.mkdir(parents=True, exist_ok=True)
    branch = f"auto/{tid}"
    git(repo, "worktree", "add", "-f", "-B", branch, str(wt), base)
    return base, wt, branch


def remove_worktree(repo, wt):
    if wt.exists():
        git(repo, "worktree", "remove", "--force", str(wt), check=False)
        if wt.exists():
            shutil.rmtree(wt, ignore_errors=True)
    git(repo, "worktree", "prune", check=False)


def reset_worktree(wt):
    """跑完「改之前」的關卡後，把關卡產生的暫存檔清掉，讓 AI 從乾淨的原始程式開始。"""
    git(wt, "checkout", "--", ".", check=False)
    git(wt, "clean", "-fdq", check=False)


def collect_changes(wt, base, junk):
    """把 AI 的修改整理成「相對於原始 commit」的清單（排除 __pycache__ 這類暫存檔）。"""
    notes = []
    head = git(wt, "rev-parse", "HEAD").strip()
    if head != base:
        git(wt, "reset", "--soft", base)
        notes.append("AI 自己做了 commit，已併回這次修改一起檢查")
    git(wt, "add", "-A")
    staged = [p for p in git(wt, "diff", "--cached", "--name-only", "-z", base).split("\0") if p]
    junk_files = [p for p in staged if match_any(p, junk)]
    for i in range(0, len(junk_files), 50):
        git(wt, "reset", "-q", base, "--", *junk_files[i:i + 50], check=False)
    files = []
    for line in git(wt, "diff", "--cached", "--numstat", base).splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3:
            a, d, path = parts
            files.append({"path": path, "added": int(a) if a.isdigit() else 0,
                          "deleted": int(d) if d.isdigit() else 0, "binary": a == "-"})
    return files, notes


def scope(proj, opt):
    """這個任務可以改／不能改的路徑。任務的 allow 會蓋過專案的 protected（例：補測試任務可以改 tests/）。"""
    allow = list(opt.get("allow") or proj["allowed_paths"])
    norm = lambda p: p.replace("\\", "/")  # noqa: E731
    protect = [p for p in proj["protected_paths"]
               if not (opt.get("allow") and any(norm(p).startswith(norm(a)) or norm(a).startswith(norm(p))
                                                for a in opt["allow"]))]
    protect += list(opt.get("protect") or [])
    return allow, protect


# ================================================================ 給 AI 的任務說明
def build_prompt(proj, task, base_vals, attempt, wt):
    opt = task["optimizer"]
    allow, protect = scope(proj, opt)
    rows = []
    for g in proj["gates"]:
        req = opt.get("min_improve_pct") if g["name"] == opt.get("goal_gate") else None
        b = base_vals.get(g["name"], {})
        now = ("通過" if b.get("ok") else "沒通過") if g.get("type", "pass") == "pass" else G.fmt(b.get("value"))
        rows.append(f"| {g['name']} | `{g['run']}` | {G.describe_rule(g, req)} | {now} |")
    L = [f"# 自動優化任務 {task['id']}（專案：{proj['name']}，第 {attempt} 次）", "",
         f"工作資料夾：`{wt}`（這是專用副本，只在這裡面改）", "",
         "## 任務", f"**{task['title']}**", ""]
    if task.get("detail"):
        L += [task["detail"], ""]
    if proj.get("notes"):
        L += ["## 專案說明（Sean 寫的）", proj["notes"], ""]
    if proj.get("context_files"):
        L += ["## 開始前先讀這些檔案", *[f"- `{f}`" for f in proj["context_files"]], ""]
    L += ["## 修改限制",
          f"- 只能修改：{'、'.join(f'`{a}`' for a in allow) if allow else '專案內任何檔案（下面禁止的除外）'}",
          f"- 不能修改：{'、'.join(f'`{p}`' for p in protect) if protect else '（無）'}",
          f"- 最多改 {proj['max_changed_files']} 個檔案、合計 {proj['max_changed_lines']} 行",
          "- 不要 git commit、不要切換 branch、不要安裝套件、不要連網", "",
          "## 驗收方式（你改完後，程式會自動跑下面的指令判斷，不是你說了算）",
          "| 檢查 | 指令 | 要求 | 原始程式的結果 |", "|---|---|---|---|", *rows, ""]
    if opt.get("last_feedback"):
        L += ["## 上一次為什麼沒通過（這次一定要修正）", opt["last_feedback"], ""]
    L += ["## 工作步驟",
          "1. 先讀相關程式碼，找出要改的地方（不要一次改太多）",
          "2. 修改",
          "3. 自己跑一次上表的指令，確認都符合要求；不符合就繼續修，最多修 3 輪",
          "4. 做不到就停下來，說明原因（不要為了通過而刪測試、改驗收指令或寫死答案）",
          "",
          "## 結束時回報（3 行以內）",
          "- 改了哪些檔案、改了什麼", "- 為什麼這樣改會更好", "- 你自己跑檢查的結果"]
    return "\n".join(L) + "\n"


# ================================================================ 跑一個任務
def run_gates(proj, wt, c, log_path):
    out = {}
    for g in proj["gates"]:
        out[g["name"]] = G.run_gate(g, wt, c["gate_timeout_minutes"] * 60, log_path)
    return out


def baseline_for(proj, base, wt, c, log_path):
    key = hashlib.sha1(json.dumps([base, proj["gates"]], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    cache_file = STATE / f"baseline_{proj['name']}.json"
    cache = read_json(cache_file, {})
    if cache.get("key") == key:
        # 計時這類會浮動的數字（repeat > 1 或 volatile: true）每次都重新量，才跟改後的數字公平比較
        vals = dict(cache["values"])
        for g in proj["gates"]:
            if int(g.get("repeat", 1)) > 1 or g.get("volatile"):
                vals[g["name"]] = G.run_gate(g, wt, c["gate_timeout_minutes"] * 60, log_path)
        return vals, True
    vals = run_gates(proj, wt, c, log_path)
    write_json(cache_file, {"key": key, "base": base, "time": now_iso(), "values": vals})
    return vals, False


def judge(proj, task, files, base_vals, after_vals):
    """回傳 results（給看板顯示）與是否全部通過。"""
    opt = task["optimizer"]
    allow, protect = scope(proj, opt)
    protect = protect + [".git/"]
    results = []
    bad = [f["path"] for f in files if match_any(f["path"], protect) or (allow and not match_any(f["path"], allow))]
    if not files:
        results.append({"check": "gate|修改範圍", "ok": False, "detail": "AI 沒有修改任何檔案"})
    else:
        results.append({"check": "gate|修改範圍", "ok": not bad,
                        "detail": ("改了 " + "、".join(f["path"] for f in files[:6]) + ("…" if len(files) > 6 else ""))
                        if not bad else "改到不允許的檔案：" + "、".join(bad[:6])})
    n_lines = sum(f["added"] + f["deleted"] for f in files)
    size_ok = len(files) <= proj["max_changed_files"] and n_lines <= proj["max_changed_lines"]
    results.append({"check": "gate|修改量", "ok": size_ok and bool(files),
                    "detail": f"{len(files)} 個檔案、{n_lines} 行（上限 {proj['max_changed_files']} 個、{proj['max_changed_lines']} 行）"})
    for g in proj["gates"]:
        name = g["name"]
        b, a = base_vals.get(name, {}), after_vals.get(name)
        if a is None:
            results.append({"check": f"gate|{name}", "ok": False, "skipped": True, "detail": "沒有執行（前面的檢查已經沒通過）"})
            continue
        if g.get("type", "pass") == "pass":
            results.append({"check": f"gate|{name}", "ok": a["ok"], "detail": a["detail"],
                            "before": "通過" if b.get("ok") else "沒通過", "after": "通過" if a["ok"] else "沒通過"})
        else:
            req = opt.get("min_improve_pct") if name == opt.get("goal_gate") else None
            ok, detail = G.compare(g, b, a, req) if a.get("ok") else (False, a["detail"])
            results.append({"check": f"gate|{name}", "ok": ok, "detail": detail,
                            "before": b.get("value"), "after": a.get("value"),
                            "change_pct": round(G.change_pct(g, b.get("value"), a.get("value")), 2)
                            if a.get("value") is not None and b.get("value") is not None else None})
    return results, all(r["ok"] for r in results)


def write_report(path, task, proj, attempt, results, files, verdict, agent_tail, notes):
    L = [f"# {task['id']} 第 {attempt} 次：{verdict}", "",
         f"- 專案：{proj['name']}（{proj['repo']}）", f"- 任務：{task['title']}", f"- 時間：{now_iso()}", ""]
    if notes:
        L += ["## 備註", *[f"- {n}" for n in notes], ""]
    L += ["## 驗證結果", "| 檢查 | 結果 | 說明 |", "|---|---|---|"]
    for r in results:
        mark = "－ 沒執行" if r.get("skipped") else ("✓ 通過" if r["ok"] else "✕ 沒通過")
        L.append(f"| {r['check'].split('|', 1)[1]} | {mark} | {r['detail']} |")
    L += ["", "## 修改的檔案", "| 檔案 | +行 | -行 |", "|---|---|---|"]
    L += [f"| {f['path']} | {f['added']} | {f['deleted']} |" for f in files] or ["| （沒有） | | |"]
    L += ["", "## AI 最後的回報", "```", agent_tail.strip()[-2000:] or "（沒有輸出）", "```"]
    Path(path).write_text("\n".join(L) + "\n", encoding="utf-8")


def run_task(tid, c):
    task = find(load_tasks()["tasks"], tid)
    opt = task.get("optimizer") or {}
    if not opt.get("project"):
        projs = [p.stem for p in PROJECTS.glob("*.json")]
        if len(projs) != 1:
            update_task(tid, lambda t: t.update(status="卡住"))
            log_run(tid, "fail", "fail", "沒有指定專案（請用 optimizer.py add --project 建立任務）")
            return "卡住"
        opt = {"project": projs[0], "mission": None, "goal_gate": None, "min_improve_pct": None,
               "allow": [], "protect": [], "runs": []}
        update_task(tid, lambda t: t.update(optimizer=opt))
        task = find(load_tasks()["tasks"], tid)
    proj = load_project(opt["project"])
    attempt = task.get("attempts", 0) + 1
    logdir = LOGROOT / tid
    logdir.mkdir(parents=True, exist_ok=True)
    gate_log = logdir / f"gates_{attempt}.log"
    repo = proj["repo"]

    def to_status(t):
        t["status"] = "進行中"
        t["started"] = t.get("started") or now_iso()
    update_task(tid, to_status)
    log_run(tid, "start", "info", f"[{proj['name']}] 第 {attempt} 次：{task['title']}", project=proj["name"])
    say(f"{tid} 第 {attempt} 次開始：{task['title']}（{proj['name']}）")
    heartbeat("準備工作副本", task=tid, project=proj["name"], title=task["title"])

    wt = None
    branch = f"auto/{tid}"
    try:
        base, wt, branch = prepare_worktree(proj, tid)
        heartbeat("量測原始程式", task=tid, project=proj["name"], title=task["title"])
        base_vals, cached = baseline_for(proj, base, wt, c, gate_log)
        broken = [n for n, v in base_vals.items() if v["type"] == "pass" and not v["ok"]] + \
                 [n for n, v in base_vals.items() if v["type"] == "metric" and v["value"] is None]
        if broken:
            raise Blocked(f"原始程式本身就沒通過：{'、'.join(broken)}。AI 無法判斷改得好不好，請先修好或調整驗證指令（看 {gate_log.name}）")
        reset_worktree(wt)

        prompt = build_prompt(proj, task, base_vals, attempt, wt)
        prompt_file = logdir / f"prompt_{attempt}.md"
        prompt_file.write_text(prompt, encoding="utf-8")
        exe = shutil.which(c["opencode_cmd"]) or c["opencode_cmd"]
        # 訊息要放在 -f 前面（-f 可以接多個檔案，放後面會被當成檔名）
        cmd = [exe, "run", "Follow the task in the attached file. Work only inside the working directory.",
               "--auto", "--agent", AGENT_KEY, "--dir", str(wt)]
        if c.get("model"):
            cmd += ["--model", c["model"]]
        cmd += ["-f", str(prompt_file)]
        env = dict(c.get("opencode_env") or {})
        env["OPENCODE_CONFIG_DIR"] = str(AGENT_DIR)
        until = (datetime.now() + timedelta(minutes=c["agent_timeout_minutes"])).replace(microsecond=0).isoformat()
        heartbeat("AI 修改中", task=tid, project=proj["name"], title=task["title"], busy_until=until)
        say(f"{tid} 交給 AI（最多 {c['agent_timeout_minutes']} 分鐘）")
        rc, agent_out, secs = G.run_cmd(cmd, wt, c["agent_timeout_minutes"] * 60,
                                        logdir / f"agent_{attempt}.log", env=env, shell=False)

        heartbeat("驗證中", task=tid, project=proj["name"], title=task["title"])
        files, notes = collect_changes(wt, base, DEFAULT_JUNK + proj.get("ignore", []))
        if rc not in (0, None) and not files:
            # OpenCode 本身沒跑起來（Strata 沒開、模型名稱錯…）：不算 AI 的失敗次數
            tail = " ".join(agent_out.strip().splitlines()[-3:])[:300]
            raise AgentDown(f"OpenCode 沒有正常執行（回傳碼 {rc}）：{tail}")
        if rc is None:
            notes.append(f"AI 超過 {c['agent_timeout_minutes']} 分鐘沒做完，被中止；仍檢查它已完成的修改")
        elif rc != 0:
            notes.append(f"OpenCode 回傳碼 {rc}（看 agent_{attempt}.log）")
        results, _ = judge(proj, task, files, base_vals, {})
        guards_ok = all(r["ok"] for r in results[:2])
        after_vals = run_gates(proj, wt, c, gate_log) if guards_ok else {}
        results, passed = judge(proj, task, files, base_vals, after_vals)
        n_ok = sum(r["ok"] for r in results)
        patch = logdir / f"{'change' if passed else 'rejected'}_{attempt}.patch"
        patch.write_text(git(wt, "diff", "--cached", base), encoding="utf-8")

        if passed:
            git(wt, "-c", "user.name=AI 自動優化", "-c", "user.email=optimizer@local", "commit", "-q",
                "-m", f"[AI 自動優化] {tid} {task['title']}\n\n" +
                "\n".join(f"- {r['check'].split('|', 1)[1]}：{r['detail']}" for r in results))
            commit = git(wt, "rev-parse", "--short", "HEAD").strip()
            verdict = f"通過 → branch {branch}（{commit}）等你合併"
        else:
            verdict = "沒通過"
        report = logdir / f"report_{attempt}.md"
        write_report(report, task, proj, attempt, results, files, verdict, agent_out[-3000:], notes)
        fails = [r for r in results if not r["ok"]]
        feedback = "\n".join(f"- {r['check'].split('|', 1)[1]}：{r['detail']}" for r in fails
                             if not r["detail"].startswith("沒有執行"))

        def finish(t):
            t["attempts"] = attempt
            t["last_check"] = {"time": now_iso(), "passed": passed, "results": results}
            o = t["optimizer"]
            o["base_commit"] = base
            o["runs"].append({"time": now_iso(), "attempt": attempt, "passed": passed, "minutes": round(secs / 60, 1),
                              "files": len(files), "lines": sum(f["added"] + f["deleted"] for f in files),
                              "report": str(report.relative_to(common.ROOT)).replace("\\", "/")})
            rel_report = str(report.relative_to(common.ROOT)).replace("\\", "/")
            if rel_report not in t["outputs"]:
                t["outputs"].append(rel_report)
            if passed:
                o["branch"] = branch
                o["last_feedback"] = None
                t["status"] = "待驗收"
            else:
                o["last_feedback"] = feedback
                t["status"] = "卡住" if attempt >= c["max_attempts"] else "退回"
                if t["status"] == "卡住":
                    t["notes"].append({"time": now_iso(), "text": f"試了 {attempt} 次都沒通過。最後一次："
                                       + "；".join(l.lstrip("- ") for l in feedback.splitlines())[:300]})
            if notes:
                t["notes"].append({"time": now_iso(), "text": "；".join(notes)})
        t = update_task(tid, finish)
        log_run(tid, "check", "ok" if passed else "fail", f"自動驗證 {n_ok}/{len(results)} 通過" +
                ("" if passed else "：" + "；".join(f"{r['check'].split('|', 1)[1]} {r['detail']}" for r in fails)[:300]),
                results=results, project=proj["name"])
        if passed:
            log_run(tid, "finish", "ok", verdict, outputs=[branch], project=proj["name"])
            say(f"{tid} {verdict}")
        else:
            msg = ("失敗 3 次 → 卡住，需要你處理" if t["status"] == "卡住" else "退回，下一輪帶著失敗原因重做")
            log_run(tid, "fail", "fail", f"第 {attempt} 次沒通過，{msg}", project=proj["name"])
            say(f"{tid} 沒通過（{msg}）")
            if t["status"] == "卡住":
                mission_cooldown(t, c)
        return t["status"]
    except AgentDown as e:
        msg = str(e)

        def back(t):
            t["status"] = "退回" if t.get("attempts") else "待辦"
            t["notes"].append({"time": now_iso(), "text": msg})
        update_task(tid, back)
        log_run(tid, "fail", "fail", f"{e}（不算失敗次數，稍後重試）", project=proj["name"])
        say(f"{tid} {e}")
        return "AI 無法執行"
    except Blocked as e:
        msg = str(e)

        def blk(t):
            t["status"] = "卡住"
            t["notes"].append({"time": now_iso(), "text": msg})
        t = update_task(tid, blk)
        mission_cooldown(t, c)
        log_run(tid, "fail", "fail", str(e), project=proj["name"])
        say(f"{tid} 卡住：{e}")
        return "卡住"
    except Exception as e:  # git 或系統錯誤：不算 AI 的失敗次數，標成卡住讓你看
        msg = str(e)

        def err(t):
            t["status"] = "卡住"
            t["notes"].append({"time": now_iso(), "text": f"系統錯誤：{msg}"})
        t = update_task(tid, err)
        mission_cooldown(t, c)
        log_run(tid, "fail", "fail", f"系統錯誤：{e}", project=proj["name"])
        say(f"{tid} 系統錯誤：{e}")
        return "卡住"
    finally:
        if wt is not None:
            remove_worktree(repo, wt)
        cur = find(load_tasks()["tasks"], tid)
        if cur and cur["status"] != "待驗收":
            git(repo, "branch", "-D", branch, check=False)


class Blocked(Exception):
    pass


class AgentDown(Exception):
    pass


# ================================================================ 循環
class SingleInstance:
    """同一時間只允許一個 loop / run-once 在跑（共用一張 GPU）。"""

    def __enter__(self):
        STATE.mkdir(parents=True, exist_ok=True)
        self.f = open(STATE / "loop.lock", "a+")
        try:
            if os.name == "nt":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit("[錯誤] 自動優化已經在另一個視窗執行中（同時只能跑一個）。")
        return self

    def __exit__(self, *a):
        self.f.close()


def recover_interrupted():
    """上次如果在任務進行中被關掉，把那個任務改回「退回」，下次重跑。"""
    for t in open_tasks():
        if t["status"] == "進行中":
            update_task(t["id"], lambda x: (x.update(status="退回"), x["notes"].append(
                {"time": now_iso(), "text": "上次執行被中斷（視窗被關或電腦重開），重新排隊"})))
            log_run(t["id"], "note", "info", "上次執行被中斷，重新排隊")


def check_ready(c):
    if not shutil.which(c["opencode_cmd"]) and not Path(c["opencode_cmd"]).exists():
        raise SystemExit(f"[錯誤] 找不到 OpenCode（{c['opencode_cmd']}）。請在 optimizer/config.json 的 opencode_cmd 填完整路徑。")
    if not shutil.which("git"):
        raise SystemExit("[錯誤] 找不到 git。")
    if not list(PROJECTS.glob("*.json")):
        raise SystemExit("[錯誤] 還沒有專案設定。先跑 optimizer.py demo 或照 README 建立 optimizer/projects/<名稱>.json")


def one_round(c, task_id=None):
    if task_id:
        t = find(load_tasks()["tasks"], task_id)
        if not t or t.get("agent") != AGENT_KEY:
            raise SystemExit(f"[錯誤] {task_id} 不是自動優化任務")
        tid = t["id"]
    else:
        tid = pick_task(c)
    if not tid:
        return None
    return run_task(tid, c)


def cmd_loop(a):
    c = cfg()
    check_ready(c)
    ensure_agent_registered()
    with SingleInstance():
        recover_interrupted()
        say("自動優化循環啟動。暫停：建立 optimizer/PAUSE 檔（或雙擊 PAUSE_OPTIMIZER.bat）；結束：Ctrl+C")
        try:
            while True:
                c = cfg()  # 每輪重讀，改設定不用重開
                nxt = (datetime.now() + timedelta(minutes=c["interval_minutes"])).replace(microsecond=0).isoformat()
                if PAUSE_FILE.exists():
                    heartbeat("暫停中", next_check=nxt)
                    time.sleep(60)
                    continue
                if not in_active_hours(c):
                    heartbeat("非執行時段", next_check=nxt, active_hours=c["active_hours"])
                    time.sleep(60)
                    continue
                if runs_today() >= c["max_runs_per_day"]:
                    heartbeat("今日已達上限", next_check=nxt, limit=c["max_runs_per_day"])
                    time.sleep(300)
                    continue
                result = one_round(c)
                if result == "AI 無法執行":
                    wait = c["interval_minutes"] * 2
                    heartbeat("AI 無法執行，稍後重試", next_check=(datetime.now() + timedelta(minutes=wait)).replace(microsecond=0).isoformat(),
                              hint="確認 Strata 有開、OpenCode 能正常使用；細節看 logs/optimizer/<任務>/agent_N.log")
                    say(f"OpenCode 無法執行，{wait} 分鐘後重試")
                    time.sleep(wait * 60)
                elif result is None:
                    heartbeat("待命（沒有任務）", next_check=nxt)
                    say(f"沒有任務，{c['interval_minutes']} 分鐘後再看")
                    time.sleep(c["interval_minutes"] * 60)
                else:
                    heartbeat("休息", next_check=(datetime.now() + timedelta(seconds=c["pause_between_tasks_s"])).replace(microsecond=0).isoformat())
                    time.sleep(c["pause_between_tasks_s"])
        except KeyboardInterrupt:
            heartbeat("已停止")
            say("已停止。")


def cmd_run_once(a):
    c = cfg()
    check_ready(c)
    ensure_agent_registered()
    with SingleInstance():
        recover_interrupted()
        r = one_round(c, a.task)
        heartbeat("已停止" if not a.keep_alive else "待命（沒有任務）")
        print("沒有可做的任務（看板沒有 optimizer 任務，常駐任務也都在冷卻或等你合併）" if r is None else f"結果：{r}")


# ================================================================ 其他指令
def cmd_init(a):
    for d in (PROJECTS, STATE, WORK, LOGROOT):
        d.mkdir(parents=True, exist_ok=True)
    if not CFG_FILE.exists():
        write_json(CFG_FILE, DEFAULT_CFG)
        print(f"已建立設定檔：{CFG_FILE}")
    else:
        print("設定檔已存在，不覆蓋。")
    import subprocess
    subprocess.run([sys.executable, str(common.ROOT / "tools" / "board.py"), "init"])
    ensure_agent_registered()
    print("已把「自動優化」加入專員名單。")
    c = cfg()
    print(f"OpenCode：{shutil.which(c['opencode_cmd']) or '找不到 → 請在 optimizer/config.json 填 opencode_cmd 完整路徑'}")
    print(f"git：{shutil.which('git') or '找不到'}")
    print("下一步：python optimizer/optimizer.py demo   （建立示範專案先試跑）")


def cmd_demo(a):
    src = HERE / "_示範專案"
    repo = WORK / "demo-repo"
    if repo.exists():
        print(f"示範專案已存在：{repo}")
    else:
        shutil.copytree(src, repo)
        git(repo, "init", "-q")
        git(repo, "checkout", "-q", "-b", "main")
        git(repo, "add", "-A")
        git(repo, "-c", "user.name=demo", "-c", "user.email=demo@local", "commit", "-qm", "示範專案初始版本")
        print(f"已建立示範 git 專案：{repo}")
    pj = PROJECTS / "demo.json"
    if pj.exists():
        print("projects/demo.json 已存在，不覆蓋。")
    else:
        data = read_json(HERE / "_範本" / "demo.json", {})
        data["repo"] = str(repo)
        PROJECTS.mkdir(parents=True, exist_ok=True)
        write_json(pj, data)
        print(f"已建立專案設定：{pj}")
    print("下一步：python optimizer/optimizer.py baseline demo")


def cmd_baseline(a):
    """不叫 AI，只在原始程式上跑一次驗證關卡，確認你的設定是對的。"""
    c = cfg()
    proj = load_project(a.project)
    tid = "BASELINE"
    with SingleInstance():
        base, wt, branch = prepare_worktree(proj, tid)
        log_path = LOGROOT / "_baseline" / f"{proj['name']}.log"
        if log_path.exists():
            log_path.unlink()
        try:
            print(f"專案 {proj['name']}：{proj['repo']}（{proj['base_branch']} @ {base[:8]}）")
            vals = run_gates(proj, wt, c, log_path)
        finally:
            remove_worktree(proj["repo"], wt)
            git(proj["repo"], "branch", "-D", branch, check=False)
    print(f"\n{'檢查':<16}{'結果':<10}說明")
    good = True
    for g in proj["gates"]:
        v = vals[g["name"]]
        if v["type"] == "pass":
            mark = "✓ 通過" if v["ok"] else "✕ 沒通過"
            good &= v["ok"]
        else:
            mark = "✓ 量得到" if v["value"] is not None else "✕ 量不到"
            good &= v["value"] is not None
        print(f"{g['name']:<16}{mark:<10}{v['detail']}")
    write_json(STATE / f"baseline_{proj['name']}.json", {
        "key": hashlib.sha1(json.dumps([base, proj["gates"]], sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
        "base": base, "time": now_iso(), "values": vals})
    print(f"\n完整輸出：{log_path}")
    print("全部 OK，可以開始讓 AI 跑了：START_OPTIMIZER.bat" if good else
          "有項目沒通過或量不到 → 先修正專案設定（或原始程式），AI 才有辦法被公平驗收。")
    sys.exit(0 if good else 1)


def cmd_add(a):
    proj = load_project(a.project)
    tid = create_task(proj, a.title, detail=a.detail or "", mission=None, goal_gate=a.goal_gate,
                      min_improve=a.min_improve, allow=a.allow, protect=a.protect, priority=a.priority,
                      goal=a.goal, by=a.by)
    print(f"{tid} 已建立 → 自動優化（{proj['name']}）：{a.title}")
    print("循環開著的話，下一輪就會開始；或執行 run-once --task " + tid)


def cmd_status(a):
    hb = read_json(HEARTBEAT, {})
    c = cfg()
    print(f"=== 自動優化狀態 {now_iso()} ===")
    if hb:
        age = (datetime.now() - (parse_iso(hb.get("time", "")) or datetime.now())).total_seconds() / 60
        print(f"循環：{hb.get('phase')}（{age:.0f} 分鐘前更新）" + (f"  任務 {hb['task']}" if hb.get("task") else ""))
    else:
        print("循環：從沒啟動過")
    print(f"暫停檔：{'有（暫停中）' if PAUSE_FILE.exists() else '無'}　執行時段：{c['active_hours']}"
          f"{'＋週末全天' if c['weekend_all_day'] else ''}　今日已跑 {runs_today()}/{c['max_runs_per_day']} 次")
    tasks = open_tasks()
    for st in ["待驗收", "卡住", "退回", "進行中", "待辦"]:
        group = [t for t in tasks if t["status"] == st]
        if group:
            print(f"\n{st}（{len(group)}）")
            for t in group:
                o = t.get("optimizer") or {}
                extra = f"  branch {o['branch']}" if st == "待驗收" and o.get("branch") else ""
                print(f"  {t['id']} [{o.get('project')}] {t['title']}（第 {t.get('attempts', 0)} 次）{extra}")
    print("\n專案：" + ("、".join(p.stem for p in PROJECTS.glob("*.json")) or "（沒有）"))


def cmd_projects(a):
    """列出專案與驗證關卡（給你和主管 AI 看：每個專案「好不好」是怎麼判斷的）。"""
    projs = all_projects()
    if not projs:
        print("還沒有專案。先跑 optimizer.py demo，或照 docs/05 建立 optimizer/projects/<名稱>.json")
        return
    for p in projs:
        base = read_json(STATE / f"baseline_{p['name']}.json", {})
        vals = base.get("values", {})
        print(f"## 專案 {p['name']}（{p['repo']}，{p['base_branch']}）")
        if p.get("notes"):
            print(f"說明：{p['notes']}")
        allow = "、".join(p["allowed_paths"]) or "全部"
        print(f"可改：{allow}　不可改：{'、'.join(p['protected_paths']) or '無'}　上限：{p['max_changed_files']} 檔 / {p['max_changed_lines']} 行")
        print("| 驗證關卡 | 指令 | 規則 | 原始程式 |")
        print("|---|---|---|---|")
        for g in p["gates"]:
            v = vals.get(g["name"])
            now = "—" if not v else (("通過" if v.get("ok") else "沒通過") if g.get("type", "pass") == "pass" else G.fmt(v.get("value")))
            print(f"| {g['name']} | `{g['run']}` | {G.describe_rule(g)} | {now} |")
        if p["missions"]:
            print("常駐任務：" + "；".join(f"{m['id']}＝{m.get('title', '')}" + (f"（改善 {m['goal_gate']} ≥ {m.get('min_improve_pct', 0)}%）" if m.get("goal_gate") else "") for m in p["missions"]))
        print()


def cmd_show(a):
    t = find(load_tasks()["tasks"], a.task)
    if not t or t.get("agent") != AGENT_KEY:
        raise SystemExit(f"[錯誤] {a.task} 不是自動優化任務")
    o = t["optimizer"]
    print(f"{t['id']} [{t['status']}] {t['title']}（專案 {o['project']}，第 {t.get('attempts', 0)} 次）")
    lc = t.get("last_check")
    if lc:
        print("\n最近一次驗證：")
        for r in lc["results"]:
            print(f"  {'✓' if r['ok'] else '✕'} {r['check'].split('|', 1)[1]}：{r['detail']}")
    if o.get("branch"):
        proj = load_project(o["project"])
        print(f"\nbranch：{o['branch']}")
        print(f"看修改內容：git -C \"{proj['repo']}\" diff {proj['base_branch']}...{o['branch']}")
        print(git(proj["repo"], "diff", "--stat", f"{proj['base_branch']}...{o['branch']}", check=False))
    if o.get("runs"):
        print("報告：" + o["runs"][-1]["report"])


def cmd_accept(a):
    t = find(load_tasks()["tasks"], a.task)
    if not t or t.get("agent") != AGENT_KEY or t["status"] != "待驗收":
        raise SystemExit(f"[錯誤] {a.task} 不是「待驗收」的自動優化任務")
    o = t["optimizer"]
    proj = load_project(o["project"])
    repo = proj["repo"]
    if a.merge:
        cur = git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
        if cur != proj["base_branch"]:
            raise SystemExit(f"[錯誤] 你的專案現在在 {cur}，請先切回 {proj['base_branch']} 再合併")
        dirty = [l for l in git(repo, "status", "--porcelain", "--untracked-files=no").splitlines() if l.strip()]
        if dirty:
            raise SystemExit("[錯誤] 你的專案有還沒 commit 的修改，先處理好再合併（AI 不會動你未存的檔案）")
        rc, out, _ = G.run_cmd(["git", "merge", "--no-ff", o["branch"], "-m",
                                f"合併 AI 自動優化 {t['id']}：{t['title']}"], repo, 300, shell=False)
        if rc != 0:
            git(repo, "merge", "--abort", check=False)
            raise SystemExit(f"[錯誤] 合併有衝突，已取消合併。請手動處理：git merge {o['branch']}\n{out[-500:]}")
        git(repo, "branch", "-d", o["branch"], check=False)
        print(f"已合併 {o['branch']} 到 {proj['base_branch']}。")

    def done(x):
        x["status"] = "完成"
        x["finished"] = now_iso()
        if a.note:
            x["notes"].append({"time": now_iso(), "text": a.note})
    update_task(t["id"], done)
    log_run(t["id"], "update", "ok", "Sean 接受" + ("並合併" if a.merge else "") + (f"：{a.note}" if a.note else ""),
            project=proj["name"], by="sean")
    print(f"{t['id']} → 完成")


def cmd_reject(a):
    t = find(load_tasks()["tasks"], a.task)
    if not t or t.get("agent") != AGENT_KEY:
        raise SystemExit(f"[錯誤] {a.task} 不是自動優化任務")
    o = t["optimizer"]
    proj = load_project(o["project"])
    if o.get("branch"):
        git(proj["repo"], "branch", "-D", o["branch"], check=False)

    def rej(x):
        x["status"] = "取消"
        x["notes"].append({"time": now_iso(), "text": "Sean 不採用：" + (a.reason or "（沒寫原因）")})
    update_task(t["id"], rej)
    log_run(t["id"], "update", "info", "Sean 不採用：" + (a.reason or "（沒寫原因）"), project=proj["name"], by="sean")
    print(f"{t['id']} → 取消（branch 已刪除，修改內容仍保留在 logs/optimizer/{t['id']}/）")


def cmd_pause(a):
    PAUSE_FILE.write_text("刪掉這個檔案（或執行 optimizer.py resume）就會繼續\n", encoding="utf-8")
    print("已暫停：目前這一輪做完後就停下來等待。")


def cmd_resume(a):
    if PAUSE_FILE.exists():
        PAUSE_FILE.unlink()
    print("已恢復。")


def main():
    setup_console()
    p = argparse.ArgumentParser(description="自動優化工程師")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("demo")
    s = sub.add_parser("baseline")
    s.add_argument("project")
    s = sub.add_parser("add")
    s.add_argument("--project", required=True)
    s.add_argument("--title", required=True)
    s.add_argument("--detail")
    s.add_argument("--goal-gate", help="要改善的驗證關卡名稱（例：執行時間(秒)）")
    s.add_argument("--min-improve", type=float, help="至少改善幾 %%")
    s.add_argument("--allow", action="append", help="這個任務只能改的路徑")
    s.add_argument("--protect", action="append", help="這個任務不能改的路徑")
    s.add_argument("--priority", default="中", choices=["高", "中", "低"])
    s.add_argument("--goal", help="掛到哪個每週目標 G-xxx")
    s.add_argument("--by", default="supervisor")
    s = sub.add_parser("run-once")
    s.add_argument("--task")
    s.add_argument("--keep-alive", action="store_true", help=argparse.SUPPRESS)
    sub.add_parser("loop")
    sub.add_parser("status")
    sub.add_parser("projects")
    s = sub.add_parser("show")
    s.add_argument("task")
    s = sub.add_parser("accept")
    s.add_argument("task")
    s.add_argument("--merge", action="store_true")
    s.add_argument("--note")
    s = sub.add_parser("reject")
    s.add_argument("task")
    s.add_argument("--reason")
    sub.add_parser("pause")
    sub.add_parser("resume")
    a = p.parse_args()
    {"init": cmd_init, "demo": cmd_demo, "baseline": cmd_baseline, "add": cmd_add, "run-once": cmd_run_once,
     "loop": cmd_loop, "status": cmd_status, "projects": cmd_projects, "show": cmd_show, "accept": cmd_accept, "reject": cmd_reject,
     "pause": cmd_pause, "resume": cmd_resume}[a.cmd](a)


if __name__ == "__main__":
    main()
