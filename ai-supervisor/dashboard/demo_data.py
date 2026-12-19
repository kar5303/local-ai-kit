# -*- coding: utf-8 -*-
"""範例資料（serve.py --demo 使用）。時間都以「現在」往回推算，所以任何時候打開都像正在運作。
內容全部是虛構的示範，不是你的真實任務。"""
import random
from datetime import datetime, timedelta


def _t(dt):
    return dt.replace(microsecond=0).isoformat()


def build(week):
    now = datetime.now()
    rnd = random.Random(42)
    agents = [
        {"key": "supervisor", "name": "主管", "role": "拆任務・派工・驗收・建議"},
        {"key": "ppt", "name": "PPT 美化", "role": "依你的風格整理簡報"},
        {"key": "fea", "name": "分析自動化", "role": "執行 ANSYS / PrePoMax 自動化並整理結果"},
        {"key": "video", "name": "影片製作", "role": "FEA 說明影片腳本與合成"},
        {"key": "qa", "name": "品質檢查", "role": "依完成標準驗收"},
    ]
    goals = [
        {"id": "G-001", "week": week, "title": "週報簡報自動美化上線", "why": "每週省下排版時間",
         "status": "進行中", "key_results": [
             {"text": "建立 knowledge/ppt-style.md 風格檔", "done": True},
             {"text": "產出 1 份週報並通過驗收", "done": False},
             {"text": "經理看過並給回饋", "done": False}]},
        {"id": "G-002", "week": week, "title": "分析自動化接上 AI 主管", "why": "分析跑完自動整理摘要",
         "status": "進行中", "key_results": [
             {"text": "自動化指令寫進 knowledge/fea-automation.md", "done": True},
             {"text": "3 個機型跑完並產出摘要 JSON", "done": False}]},
        {"id": "G-003", "week": week, "title": "FEA 說明影片試作 1 支", "why": "對內教育訓練",
         "status": "進行中", "key_results": [
             {"text": "腳本與分鏡", "done": True},
             {"text": "60 秒成片", "done": False}]},
    ]

    def task(i, title, agent, goal, status, prio="中", due=None, checks=None, acc=None, attempts=0, hrs=0):
        created = now - timedelta(hours=hrs + 30)
        t = {"id": f"T-{i:03d}", "title": title, "detail": "", "agent": agent, "goal": goal, "parent": None,
             "priority": prio, "due": due, "status": status, "acceptance": acc or [], "checks": checks or [],
             "review": False, "attempts": attempts, "outputs": [], "created": _t(created), "updated": _t(now - timedelta(hours=hrs)),
             "started": _t(created + timedelta(hours=1)) if status != "待辦" else None,
             "finished": _t(now - timedelta(hours=hrs)) if status == "完成" else None, "notes": []}
        return t

    d = lambda n: (now + timedelta(days=n)).date().isoformat()
    tasks = [
        task(1, "整理 PPT 風格檔（字型、配色、版型）", "ppt", "G-001", "完成", "高", checks=["exists|knowledge/ppt-style.md"], acc=["列出字型、配色、標題樣式"], attempts=1, hrs=40),
        task(2, "美化 W51 週報簡報", "ppt", "G-001", "待驗收", "高", d(1), ["pptx|outputs/ppt/W51週報.pptx|8", "newer|outputs/ppt/W51週報.pptx"], ["符合風格檔", "每頁一個重點"], hrs=1),
        task(3, "週報加入流程圖與比較表", "ppt", "G-001", "待辦", "中", d(2), ["pptx|outputs/ppt/W51週報.pptx|10"]),
        task(4, "立柱機型 A 靜態分析自動化", "fea", "G-002", "完成", "高", checks=["json|outputs/fea/A/summary.json|max_stress_MPa,max_disp_mm"], attempts=1, hrs=20),
        task(5, "立柱機型 B 靜態分析自動化", "fea", "G-002", "進行中", "高", d(1), ["json|outputs/fea/B/summary.json|max_stress_MPa,max_disp_mm"], hrs=0.5),
        task(6, "立柱機型 C 靜態分析自動化", "fea", "G-002", "退回", "中", d(2), ["json|outputs/fea/C/summary.json|max_stress_MPa,max_disp_mm"], attempts=1, hrs=3),
        task(7, "三機型結果比較表", "fea", "G-002", "待辦", "中", d(3), ["exists|outputs/fea/比較表.md"]),
        task(8, "說明影片腳本與分鏡", "video", "G-003", "完成", "中", checks=["exists|outputs/video/腳本.md"], attempts=1, hrs=26),
        task(9, "產生應力雲圖動畫素材", "video", "G-003", "進行中", "中", d(3), ["count|outputs/video/frames/*.png|60"], hrs=6),
        task(10, "合成 60 秒說明影片", "video", "G-003", "待辦", "低", d(4), ["video|outputs/video/說明影片.mp4"]),
        task(11, "核對週報數字與分析結果一致", "qa", "G-001", "待辦", "中", d(2)),
        task(12, "ERDS 申請單欄位整理", "supervisor", None, "卡住", "低", d(-1), ["exists|outputs/erds/欄位.md"], attempts=3, hrs=28),
    ]
    tasks[1]["last_check"] = None

    runs = []
    keys = ["supervisor", "ppt", "fea", "video", "qa"]
    for day in range(13, 0, -1):
        base = now - timedelta(days=day)
        if base.weekday() >= 5:
            n = rnd.randint(0, 2)
        else:
            n = rnd.randint(6, 16)
        for _ in range(n):
            ts = base.replace(hour=rnd.randint(8, 18), minute=rnd.randint(0, 59), second=0)
            a = rnd.choice(keys)
            ev = rnd.choices(["start", "finish", "check", "note", "fail"], [4, 4, 3, 2, 1])[0]
            st = {"finish": "ok", "fail": "fail", "start": "info", "note": "info"}.get(ev)
            if ev == "check":
                a = "qa"
                st = "ok" if rnd.random() > 0.25 else "fail"
            runs.append({"time": _t(ts), "agent": a, "task": f"T-{rnd.randint(1, 12):03d}", "event": ev,
                         "status": st, "summary": {"start": "開始處理", "finish": "交件", "check": "自動驗收",
                                                   "note": "進度備註", "fail": "執行失敗"}[ev]})
    today = [
        (9.0, "supervisor", "T-005", "assign", "info", "派工給 fea：立柱機型 B 靜態分析自動化"),
        (8.5, "fea", "T-006", "finish", "ok", "交件：機型 C 摘要 JSON"),
        (8.4, "qa", "T-006", "check", "fail", "自動驗收 0/1 通過：缺少 max_disp_mm → 退回給 fea"),
        (6.0, "video", "T-009", "start", "info", "開始產生應力雲圖動畫素材"),
        (2.0, "ppt", "T-002", "start", "info", "開始美化 W51 週報"),
        (1.0, "ppt", "T-002", "finish", "ok", "交件：W51 週報 9 頁"),
        (0.5, "fea", "T-005", "start", "info", "開始執行機型 B 自動化腳本"),
        (0.2, "supervisor", None, "note", "info", "晨會完成，今日優先：T-002 驗收、T-006 修正、T-005"),
    ]
    for h, a, tk, ev, st, sm in today:
        runs.append({"time": _t(now - timedelta(hours=h)), "agent": a, "task": tk, "event": ev, "status": st, "summary": sm})
    runs.sort(key=lambda r: r["time"])

    def pct(g):
        linked = [t for t in tasks if t["goal"] == g["id"]]
        krs = g["key_results"]
        parts = [sum(t["status"] == "完成" for t in linked) / len(linked), sum(k["done"] for k in krs) / len(krs)]
        return round(100 * sum(parts) / len(parts))
    rows = "\n".join(f"| {g['id']} {g['title']} | {pct(g)}% | {g['status']} |" for g in goals)
    report = f"""# 晨會 {now.date().isoformat()}

## 本週目標進度
| 目標 | 進度 | 狀態 |
|---|---|---|
{rows}

## 昨天完成
- T-004 立柱機型 A 靜態分析自動化（自動驗收 1/1 通過）

## 今天優先 3 件
1. T-002 驗收 W51 週報（已交件，待驗收）
2. T-006 機型 C 摘要缺 max_disp_mm → 已退回 fea 補欄位
3. T-005 機型 B 分析執行中

## 需要你決定
- T-012 已驗收 3 次未通過，狀態「卡住」：outputs/erds/欄位.md 未產生。建議改派或縮小範圍。

## 依據
以上全部來自 board/tasks.json、board/goals.json、logs/runs.jsonl，沒有推測內容。
"""
    reports = [{"name": f"{now.date().isoformat()}_晨會（範例）.md", "mtime": now.timestamp(), "content": report}]
    return {"agents": agents, "goals": goals, "tasks": tasks, "runs": runs, "reports": reports}
