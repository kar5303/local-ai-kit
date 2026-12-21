# -*- coding: utf-8 -*-
"""
任務看板 + 每週目標 + 執行紀錄（AI 主管與各專員共用）
只用 Python 標準庫，不需要安裝任何套件。

常用指令（在 ai-supervisor 資料夾執行）：
  python tools/board.py init
  python tools/board.py goal-add --title "完成 X 機型分析自動化簡報" --kr "簡報 1 份" --kr "主管審閱通過"
  python tools/board.py add --title "美化週報 PPT" --agent ppt --goal G-001 --accept "符合 knowledge/ppt-style.md" --check "pptx|outputs/ppt/週報.pptx|5"
  python tools/board.py log --task T-001 --agent ppt --event start --summary "開始美化"
  python tools/board.py log --task T-001 --agent ppt --event finish --summary "完成 8 頁" --output outputs/ppt/週報.pptx
  python tools/board.py list
  python tools/board.py summary
"""
import argparse
import sys
from datetime import datetime, timedelta

from common import (
    BOARD, GOALS_FILE, TASKS_FILE, AGENTS_FILE, CONFIG_FILE, RUNS_FILE, REPORTS,
    STATUSES, GOAL_STATUSES, DEFAULT_CONFIG, BoardLock, append_run, find,
    load_agents, load_config, load_goals, load_runs, load_tasks, next_id,
    now_iso, parse_iso, read_json, setup_console, this_week, write_json,
)

DEFAULT_AGENTS = {
    "agents": [
        {"key": "supervisor", "name": "主管", "role": "拆任務・派工・驗收・建議"},
        {"key": "ppt", "name": "PPT 美化", "role": "依你的風格整理簡報"},
        {"key": "fea", "name": "分析自動化", "role": "執行 ANSYS / PrePoMax 自動化並整理結果"},
        {"key": "video", "name": "影片製作", "role": "FEA 說明影片腳本與合成"},
        {"key": "qa", "name": "品質檢查", "role": "依完成標準驗收"},
        {"key": "optimizer", "name": "自動優化", "role": "24 小時改程式，程式驗證通過才交件"},
    ]
}

EVENT_TO_STATUS = {"start": "進行中", "finish": "待驗收", "fail": "卡住"}


def agent_keys():
    return [a["key"] for a in load_agents().get("agents", [])] or [a["key"] for a in DEFAULT_AGENTS["agents"]]


# ---------------------------------------------------------------- init
def cmd_init(args):
    BOARD.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    made = []
    for path, data in [
        (TASKS_FILE, {"tasks": []}),
        (GOALS_FILE, {"goals": []}),
        (AGENTS_FILE, DEFAULT_AGENTS),
        (CONFIG_FILE, DEFAULT_CONFIG),
    ]:
        if not path.exists():
            write_json(path, data)
            made.append(path.name)
    if not RUNS_FILE.exists():
        RUNS_FILE.parent.mkdir(parents=True, exist_ok=True)
        RUNS_FILE.touch()
        made.append(RUNS_FILE.name)
    print("已建立：" + "、".join(made) if made else "看板檔案都已存在，不需要建立。")


# ---------------------------------------------------------------- goals
def cmd_goal_add(args):
    with BoardLock():
        data = load_goals()
        gid = next_id(data["goals"], "G")
        goal = {
            "id": gid,
            "week": args.week or this_week(),
            "title": args.title,
            "why": args.why or "",
            "key_results": [{"text": k, "done": False} for k in (args.kr or [])],
            "status": "進行中",
            "created": now_iso(),
            "updated": now_iso(),
            "notes": [],
        }
        data["goals"].append(goal)
        write_json(GOALS_FILE, data)
    append_run({"time": now_iso(), "agent": "supervisor", "task": None, "goal": gid,
                "event": "goal", "status": "info", "summary": f"新增每週目標：{args.title}"})
    print(f"{gid} 已建立（{goal['week']}）：{args.title}")


def cmd_goal_update(args):
    with BoardLock():
        data = load_goals()
        g = find(data["goals"], args.id)
        if not g:
            raise SystemExit(f"[錯誤] 找不到目標 {args.id}")
        if args.status:
            if args.status not in GOAL_STATUSES:
                raise SystemExit(f"[錯誤] 狀態只能是：{'、'.join(GOAL_STATUSES)}")
            g["status"] = args.status
        if args.title:
            g["title"] = args.title
        for k in args.kr or []:
            g["key_results"].append({"text": k, "done": False})
        for n in args.kr_done or []:
            idx = int(n) - 1
            if 0 <= idx < len(g["key_results"]):
                g["key_results"][idx]["done"] = True
        if args.note:
            g["notes"].append({"time": now_iso(), "text": args.note})
        g["updated"] = now_iso()
        write_json(GOALS_FILE, data)
    print(f"{g['id']} 已更新：{g['status']}")


def goal_progress(goal, tasks):
    linked = [t for t in tasks if t.get("goal") == goal["id"] and t["status"] != "取消"]
    done = sum(1 for t in linked if t["status"] == "完成")
    krs = goal.get("key_results", [])
    kr_done = sum(1 for k in krs if k.get("done"))
    parts = []
    if linked:
        parts.append(done / len(linked))
    if krs:
        parts.append(kr_done / len(krs))
    pct = round(100 * sum(parts) / len(parts)) if parts else 0
    if goal.get("status") == "完成":
        pct = 100
    return pct, done, len(linked), kr_done, len(krs)


def cmd_goal_list(args):
    week = args.week or this_week()
    goals = [g for g in load_goals()["goals"] if args.all or g["week"] == week]
    tasks = load_tasks()["tasks"]
    if not goals:
        print(f"{week} 還沒有每週目標。用 /週目標 或 goal-add 建立。")
        return
    for g in goals:
        pct, d, n, kd, kn = goal_progress(g, tasks)
        print(f"{g['id']} [{g['status']}] {pct}%  {g['title']}  （任務 {d}/{n}，關鍵結果 {kd}/{kn}）")
        for i, k in enumerate(g.get("key_results", []), 1):
            print(f"    {i}. {'[x]' if k.get('done') else '[ ]'} {k['text']}")


# ---------------------------------------------------------------- tasks
def cmd_add(args):
    keys = agent_keys()
    if args.agent not in keys:
        raise SystemExit(f"[錯誤] agent 只能是：{', '.join(keys)}（新增專員請改 board/agents.json）")
    with BoardLock():
        data = load_tasks()
        if args.goal and not find(load_goals()["goals"], args.goal):
            raise SystemExit(f"[錯誤] 找不到目標 {args.goal}")
        tid = next_id(data["tasks"], "T")
        task = {
            "id": tid,
            "title": args.title,
            "detail": args.detail or "",
            "agent": args.agent,
            "goal": args.goal.upper() if args.goal else None,
            "parent": args.parent.upper() if args.parent else None,
            "priority": args.priority,
            "due": args.due,
            "status": "待辦",
            "acceptance": args.accept or [],
            "checks": args.check or [],
            "review": bool(args.review),
            "attempts": 0,
            "outputs": [],
            "created": now_iso(),
            "updated": now_iso(),
            "started": None,
            "finished": None,
            "notes": [],
        }
        data["tasks"].append(task)
        write_json(TASKS_FILE, data)
    append_run({"time": now_iso(), "agent": "supervisor", "task": tid, "event": "assign",
                "status": "info", "summary": f"派工給 {args.agent}：{args.title}"})
    print(f"{tid} 已建立 → {args.agent}：{args.title}")
    if not task["checks"] and not task["acceptance"]:
        print("  [提醒] 這個任務沒有完成標準，之後無法自動驗收。建議用 update --add-check 補上。")


def set_status(task, status):
    task["status"] = status
    task["updated"] = now_iso()
    if status == "進行中" and not task.get("started"):
        task["started"] = now_iso()
    if status == "完成":
        task["finished"] = now_iso()


def cmd_update(args):
    with BoardLock():
        data = load_tasks()
        t = find(data["tasks"], args.id)
        if not t:
            raise SystemExit(f"[錯誤] 找不到任務 {args.id}")
        changes = []
        if args.status:
            if args.status not in STATUSES:
                raise SystemExit(f"[錯誤] 狀態只能是：{'、'.join(STATUSES)}")
            set_status(t, args.status)
            changes.append(f"狀態→{args.status}")
        if args.agent:
            if args.agent not in agent_keys():
                raise SystemExit("[錯誤] 沒有這個專員")
            t["agent"] = args.agent
            changes.append(f"改派→{args.agent}")
        for o in args.output or []:
            if o not in t["outputs"]:
                t["outputs"].append(o)
        for c in args.add_check or []:
            t["checks"].append(c)
        for a in args.add_accept or []:
            t["acceptance"].append(a)
        if args.priority:
            t["priority"] = args.priority
        if args.due:
            t["due"] = args.due
        if args.goal:
            t["goal"] = args.goal.upper()
        if args.note:
            t["notes"].append({"time": now_iso(), "text": args.note})
        t["updated"] = now_iso()
        write_json(TASKS_FILE, data)
    if changes or args.note:
        append_run({"time": now_iso(), "agent": args.by or "supervisor", "task": t["id"], "event": "update",
                    "status": "info", "summary": "；".join(changes + ([args.note] if args.note else []))})
    print(f"{t['id']} 已更新（{t['status']}）")


def cmd_log(args):
    if args.agent not in agent_keys():
        raise SystemExit(f"[錯誤] agent 只能是：{', '.join(agent_keys())}")
    status = args.status or {"finish": "ok", "fail": "fail"}.get(args.event, "info")
    rec = {"time": now_iso(), "agent": args.agent, "task": args.task.upper() if args.task else None,
           "event": args.event, "status": status, "summary": args.summary or "",
           "outputs": args.output or []}
    if args.minutes is not None:
        rec["minutes"] = args.minutes
    with BoardLock():
        if args.task:
            data = load_tasks()
            t = find(data["tasks"], args.task)
            if not t:
                raise SystemExit(f"[錯誤] 找不到任務 {args.task}")
            new_status = EVENT_TO_STATUS.get(args.event)
            if new_status and t["status"] not in ("完成", "取消"):
                set_status(t, new_status)
            for o in args.output or []:
                if o not in t["outputs"]:
                    t["outputs"].append(o)
            t["updated"] = now_iso()
            write_json(TASKS_FILE, data)
        append_run(rec)
    print(f"已記錄：{rec['agent']} {rec['event']} {rec['task'] or ''} {rec['summary']}")


def fmt_task(t):
    due = f" 期限 {t['due']}" if t.get("due") else ""
    goal = f" [{t['goal']}]" if t.get("goal") else ""
    return f"{t['id']} [{t['status']}] ({t['agent']}, {t['priority']}){goal}{due}  {t['title']}"


def cmd_list(args):
    tasks = load_tasks()["tasks"]
    if args.status:
        tasks = [t for t in tasks if t["status"] == args.status]
    elif not args.all:
        tasks = [t for t in tasks if t["status"] not in ("完成", "取消")]
    if args.agent:
        tasks = [t for t in tasks if t["agent"] == args.agent]
    if args.goal:
        tasks = [t for t in tasks if (t.get("goal") or "") == args.goal.upper()]
    if not tasks:
        print("（沒有符合的任務）")
    for t in tasks:
        print(fmt_task(t))


def cmd_show(args):
    t = find(load_tasks()["tasks"], args.id)
    if not t:
        raise SystemExit(f"[錯誤] 找不到任務 {args.id}")
    print(fmt_task(t))
    if t.get("detail"):
        print("說明：" + t["detail"])
    print("完成標準：")
    for a in t.get("acceptance", []):
        print("  - " + a)
    print("自動檢查：")
    for c in t.get("checks", []):
        print("  - " + c)
    if t.get("outputs"):
        print("產出：" + "、".join(t["outputs"]))
    print(f"驗收次數：{t.get('attempts', 0)}")
    for n in t.get("notes", [])[-5:]:
        print(f"  備註 {n['time']}：{n['text']}")
    runs = [r for r in load_runs() if (r.get("task") or "") == t["id"]][-8:]
    if runs:
        print("最近紀錄：")
        for r in runs:
            print(f"  {r['time']} {r['agent']} {r['event']}/{r['status']} {r.get('summary', '')}")


# ---------------------------------------------------------------- summary
def stale_tasks(tasks, runs, hours):
    last = {}
    for r in runs:
        if r.get("task"):
            last[r["task"]] = r["time"]
    out = []
    limit = datetime.now() - timedelta(hours=hours)
    for t in tasks:
        if t["status"] != "進行中":
            continue
        ts = parse_iso(last.get(t["id"]) or t.get("started") or t["updated"])
        if ts and ts < limit:
            out.append((t, ts))
    return out


def cmd_summary(args):
    cfg = load_config()
    tasks = load_tasks()["tasks"]
    goals = load_goals()["goals"]
    runs = load_runs()
    week = this_week()
    print(f"=== 看板摘要 {now_iso()}（{week}）===")

    wk = [g for g in goals if g["week"] == week]
    print("\n【本週目標】" + ("" if wk else "尚未設定 → 建議先跑 /週目標"))
    for g in wk:
        pct, d, n, kd, kn = goal_progress(g, tasks)
        print(f"- {g['id']} {pct}% [{g['status']}] {g['title']}（任務 {d}/{n}，關鍵結果 {kd}/{kn}）")

    print("\n【任務狀態】")
    for st in ["卡住", "退回", "待驗收", "進行中", "待辦"]:
        group = [t for t in tasks if t["status"] == st]
        if group:
            print(f"{st}（{len(group)}）")
            for t in group:
                print("  " + fmt_task(t))
    today = datetime.now().date()
    overdue = [t for t in tasks if t.get("due") and t["status"] not in ("完成", "取消")
               and t["due"] < today.isoformat()]
    if overdue:
        print("\n【已過期限】")
        for t in overdue:
            print("  " + fmt_task(t))
    st = stale_tasks(tasks, runs, cfg["stale_hours"])
    if st:
        print(f"\n【可能卡住：進行中但超過 {cfg['stale_hours']} 小時沒有紀錄】")
        for t, ts in st:
            print(f"  {t['id']} 最後紀錄 {ts.isoformat()}  {t['title']}")

    since = datetime.now() - timedelta(days=args.days)
    recent = [r for r in runs if (parse_iso(r["time"]) or datetime.min) >= since]
    print(f"\n【近 {args.days} 天執行紀錄】共 {len(recent)} 筆")
    by_agent = {}
    for r in recent:
        a = by_agent.setdefault(r["agent"], {"ok": 0, "fail": 0, "info": 0})
        a[r.get("status", "info")] = a.get(r.get("status", "info"), 0) + 1
    for k, v in by_agent.items():
        print(f"  {k}: 成功 {v.get('ok', 0)}、失敗 {v.get('fail', 0)}、其他 {v.get('info', 0)}")
    fails = [r for r in recent if r.get("status") == "fail"][-5:]
    if fails:
        print("  最近失敗：")
        for r in fails:
            print(f"    {r['time']} {r['agent']} {r.get('task') or ''} {r.get('summary', '')}")
    done_recent = [t for t in tasks if t["status"] == "完成" and (parse_iso(t.get("finished") or "") or datetime.min) >= since]
    if done_recent:
        print(f"\n【近 {args.days} 天完成】")
        for t in done_recent:
            print("  " + fmt_task(t))


# ---------------------------------------------------------------- main
def main():
    setup_console()
    p = argparse.ArgumentParser(description="AI 主管任務看板")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="建立看板檔案")

    s = sub.add_parser("goal-add", help="新增每週目標")
    s.add_argument("--title", required=True)
    s.add_argument("--why")
    s.add_argument("--kr", action="append", help="關鍵結果，可重複")
    s.add_argument("--week", help="例如 2026-W52，預設本週")

    s = sub.add_parser("goal-update", help="更新每週目標")
    s.add_argument("id")
    s.add_argument("--status")
    s.add_argument("--title")
    s.add_argument("--kr", action="append", help="新增關鍵結果")
    s.add_argument("--kr-done", action="append", help="把第 N 個關鍵結果標成完成")
    s.add_argument("--note")

    s = sub.add_parser("goal-list", help="列出每週目標")
    s.add_argument("--week")
    s.add_argument("--all", action="store_true")

    s = sub.add_parser("add", help="新增任務")
    s.add_argument("--title", required=True)
    s.add_argument("--agent", required=True)
    s.add_argument("--goal")
    s.add_argument("--parent")
    s.add_argument("--detail")
    s.add_argument("--priority", default="中", choices=["高", "中", "低"])
    s.add_argument("--due", help="YYYY-MM-DD")
    s.add_argument("--accept", action="append", help="完成標準（文字，給 QA 看），可重複")
    s.add_argument("--check", action="append", help="自動檢查，例如 pptx|outputs/ppt/a.pptx|5，可重複")
    s.add_argument("--review", action="store_true", help="自動檢查通過後還要 QA 人工判讀")

    s = sub.add_parser("update", help="更新任務")
    s.add_argument("id")
    s.add_argument("--status")
    s.add_argument("--agent")
    s.add_argument("--goal")
    s.add_argument("--priority", choices=["高", "中", "低"])
    s.add_argument("--due")
    s.add_argument("--output", action="append")
    s.add_argument("--add-check", action="append")
    s.add_argument("--add-accept", action="append")
    s.add_argument("--note")
    s.add_argument("--by", help="是誰更新的（預設 supervisor）")

    s = sub.add_parser("log", help="寫一筆執行紀錄")
    s.add_argument("--agent", required=True)
    s.add_argument("--task")
    s.add_argument("--event", required=True, choices=["start", "finish", "fail", "note"])
    s.add_argument("--status", choices=["ok", "fail", "info"])
    s.add_argument("--summary")
    s.add_argument("--output", action="append")
    s.add_argument("--minutes", type=float)

    s = sub.add_parser("list", help="列出任務（預設未完成）")
    s.add_argument("--status")
    s.add_argument("--agent")
    s.add_argument("--goal")
    s.add_argument("--all", action="store_true")

    s = sub.add_parser("show", help="看單一任務細節")
    s.add_argument("id")

    s = sub.add_parser("summary", help="給主管看的整體摘要")
    s.add_argument("--days", type=int, default=1)

    args = p.parse_args()
    {
        "init": cmd_init, "goal-add": cmd_goal_add, "goal-update": cmd_goal_update,
        "goal-list": cmd_goal_list, "add": cmd_add, "update": cmd_update, "log": cmd_log,
        "list": cmd_list, "show": cmd_show, "summary": cmd_summary,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
