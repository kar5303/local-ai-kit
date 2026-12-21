# -*- coding: utf-8 -*-
"""
自動驗收：照任務裡寫好的「自動檢查」逐條檢查，結果寫回看板與執行紀錄。
主管不用憑感覺判斷，看的是這裡的 通過 / 不通過。

用法：
  python tools/check.py T-001            驗收一個任務
  python tools/check.py T-001 --dry-run  只檢查，不改看板
  python tools/check.py --types          列出所有檢查類型

檢查格式：類型|參數1|參數2   （用直線 | 分隔，因為 Windows 路徑裡有冒號）
"""
import argparse
import glob
import json
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime

from common import (
    TASKS_FILE, BoardLock, append_run, find, load_config, load_tasks, now_iso,
    parse_iso, resolve_path, setup_console, write_json,
)

TYPES = {
    "exists": ("exists|路徑", "檔案或資料夾存在"),
    "nonempty": ("nonempty|路徑", "檔案存在且不是空的"),
    "newer": ("newer|路徑", "檔案存在，而且是這個任務開始之後才產生／修改的（防止拿舊檔充數）"),
    "pptx": ("pptx|路徑|最少頁數", "PowerPoint 檔能正常開啟，頁數 ≥ 最少頁數"),
    "json": ("json|路徑|key1,key2", "JSON 檔能讀，且指定欄位都有值（例：最大應力、最大位移）"),
    "contains": ("contains|路徑|文字", "文字檔（md/txt/csv/log）含有指定文字"),
    "count": ("count|萬用字元路徑|最少數量", "符合的檔案數 ≥ 最少數量，例：count|outputs/video/frames/*.png|30"),
    "video": ("video|路徑", "影片檔存在且不是空的；有 ffprobe 的話再確認長度 > 0 秒"),
    "cmd": ("cmd|指令", "執行指令，回傳碼 0 才算通過（例：你公司自動化腳本的自我檢查）"),
    "gate": ("gate|關卡名稱", "自動優化任務專用：由 optimizer/optimizer.py 驗收（跟改之前比較），這裡不能單獨檢查"),
}


def task_start_time(task):
    return parse_iso(task.get("started") or task.get("created") or "") or datetime.min


def run_check(spec, task):
    parts = [p.strip() for p in spec.split("|")]
    kind = parts[0].lower()
    args = parts[1:]
    try:
        if kind == "exists":
            p = resolve_path(args[0])
            return p.exists(), f"{p} {'存在' if p.exists() else '不存在'}"
        if kind == "nonempty":
            p = resolve_path(args[0])
            ok = p.is_file() and p.stat().st_size > 0
            return ok, f"{p} 大小 {p.stat().st_size if p.exists() else 0} bytes"
        if kind == "newer":
            p = resolve_path(args[0])
            if not p.exists():
                return False, f"{p} 不存在"
            mtime = datetime.fromtimestamp(p.stat().st_mtime)
            start = task_start_time(task)
            return mtime >= start, f"修改時間 {mtime:%Y-%m-%d %H:%M}，任務開始 {start:%Y-%m-%d %H:%M}"
        if kind == "pptx":
            p = resolve_path(args[0])
            need = int(args[1]) if len(args) > 1 else 1
            if not p.is_file():
                return False, f"{p} 不存在"
            with zipfile.ZipFile(p) as z:
                slides = [n for n in z.namelist()
                          if n.startswith("ppt/slides/slide") and n.endswith(".xml")]
                bad = z.testzip()
            if bad:
                return False, f"檔案損毀：{bad}"
            return len(slides) >= need, f"共 {len(slides)} 頁（需要 ≥ {need}）"
        if kind == "json":
            p = resolve_path(args[0])
            keys = [k.strip() for k in args[1].split(",")] if len(args) > 1 else []
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            missing = [k for k in keys if data.get(k) in (None, "", [])]
            return not missing, ("欄位齊全" if not missing else "缺少：" + "、".join(missing))
        if kind == "contains":
            p = resolve_path(args[0])
            text = p.read_text(encoding="utf-8", errors="replace")
            ok = args[1] in text
            return ok, f"{'有' if ok else '沒有'}找到「{args[1]}」"
        if kind == "count":
            pattern = str(resolve_path(args[0]))
            need = int(args[1]) if len(args) > 1 else 1
            n = len(glob.glob(pattern))
            return n >= need, f"找到 {n} 個（需要 ≥ {need}）"
        if kind == "video":
            p = resolve_path(args[0])
            if not p.is_file() or p.stat().st_size == 0:
                return False, f"{p} 不存在或是空檔"
            if shutil.which("ffprobe"):
                r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                    "-of", "default=nw=1:nk=1", str(p)],
                                   capture_output=True, text=True, timeout=60)
                try:
                    dur = float(r.stdout.strip())
                except ValueError:
                    return False, "ffprobe 讀不到長度，影片可能損毀"
                return dur > 0, f"長度 {dur:.1f} 秒"
            return True, f"大小 {p.stat().st_size} bytes（沒有 ffprobe，未檢查長度）"
        if kind == "gate":
            return False, (f"這是自動優化任務的關卡，請等自動優化循環驗收，或執行 "
                           f"python optimizer/optimizer.py run-once --task {task['id']}")
        if kind == "cmd":
            cmd = "|".join(args)  # 指令本身可能含 |
            r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=1800,
                               encoding="utf-8", errors="replace")
            tail = (r.stdout + r.stderr).strip().splitlines()[-1:] or [""]
            return r.returncode == 0, f"回傳碼 {r.returncode} {tail[0][:120]}"
        return False, f"不認得的檢查類型「{kind}」（用 --types 查看）"
    except Exception as e:  # 任何錯誤都算不通過，並寫出原因
        return False, f"檢查時發生錯誤：{e}"


def main():
    setup_console()
    ap = argparse.ArgumentParser(description="自動驗收")
    ap.add_argument("task", nargs="?")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--types", action="store_true")
    ap.add_argument("--by", default="qa", help="記在誰的名下（預設 qa）")
    a = ap.parse_args()

    if a.types or not a.task:
        print("檢查類型（格式：類型|參數，用 | 分隔）：")
        for k, (fmt, desc) in TYPES.items():
            print(f"  {fmt:<34} {desc}")
        return

    cfg = load_config()
    task = find(load_tasks()["tasks"], a.task)
    if not task:
        raise SystemExit(f"[錯誤] 找不到任務 {a.task}")
    checks = task.get("checks", [])
    if task.get("agent") == "optimizer":
        print(f"{task['id']} 是自動優化任務：驗收由 optimizer 自動完成（改之前／改之後比較），不用 check.py。")
        print(f"看結果：python optimizer/optimizer.py show {task['id']}")
        sys.exit(2)
    if not checks:
        print(f"{task['id']} 沒有自動檢查項目。請主管用 board.py update {task['id']} --add-check 補上，或交給 QA 人工判讀。")
        sys.exit(2)

    results = []
    for c in checks:
        ok, msg = run_check(c, task)
        results.append({"check": c, "ok": ok, "detail": msg})
        print(f"[{'通過' if ok else '不通過'}] {c}\n        {msg}")
    passed = all(r["ok"] for r in results)
    n_ok = sum(r["ok"] for r in results)

    if a.dry_run:
        print(f"\n（試跑）{n_ok}/{len(results)} 通過，看板未修改。")
        sys.exit(0 if passed else 1)

    with BoardLock():
        data = load_tasks()
        t = find(data["tasks"], a.task)
        t["attempts"] = t.get("attempts", 0) + 1
        t["last_check"] = {"time": now_iso(), "passed": passed, "results": results}
        if passed:
            if t.get("review"):
                t["status"] = "待驗收"
                verdict = "自動檢查全部通過，等 QA 判讀內容"
            else:
                t["status"] = "完成"
                t["finished"] = now_iso()
                verdict = "自動檢查全部通過 → 完成"
        else:
            if t["attempts"] >= cfg["max_attempts"]:
                t["status"] = "卡住"
                verdict = f"第 {t['attempts']} 次驗收仍不通過 → 卡住，需要你處理"
            else:
                t["status"] = "退回"
                verdict = f"不通過（第 {t['attempts']} 次）→ 退回給 {t['agent']}"
        t["updated"] = now_iso()
        write_json(TASKS_FILE, data)
    append_run({"time": now_iso(), "agent": a.by, "task": t["id"], "event": "check",
                "status": "ok" if passed else "fail",
                "summary": f"自動驗收 {n_ok}/{len(results)} 通過：{verdict}",
                "results": results})
    print(f"\n結果：{verdict}")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
