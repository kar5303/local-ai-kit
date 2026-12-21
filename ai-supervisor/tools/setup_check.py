# -*- coding: utf-8 -*-
"""
首次設定＋環境檢查（SETUP.bat 會呼叫，也可以隨時再跑）
  1. 建立看板檔案
  2. 從 knowledge/_範本 複製出你的規範檔（已存在就不覆蓋）
  3. 檢查各專員需要的工具，列出缺什麼
"""
import importlib.util
import shutil
import socket
import subprocess
import sys

from common import ROOT, load_config, setup_console

setup_console()
ok_all = True


def line(ok, name, msg):
    global ok_all
    mark = "OK  " if ok is True else ("缺少" if ok is False else "提醒")
    if ok is False:
        ok_all = False
    print(f"  [{mark}] {name:<22} {msg}")


print("=== 1. 建立看板 ===")
subprocess.run([sys.executable, str(ROOT / "tools" / "board.py"), "init"])
(ROOT / "outputs").mkdir(exist_ok=True)
(ROOT / "logs" / "reports").mkdir(parents=True, exist_ok=True)
(ROOT / "knowledge" / "templates").mkdir(parents=True, exist_ok=True)

print("\n=== 2. 規範檔（knowledge/）===")
for src in sorted((ROOT / "knowledge" / "_範本").glob("*.md")):
    dst = ROOT / "knowledge" / src.name
    if dst.exists():
        print(f"  已存在，不覆蓋：knowledge/{src.name}")
    else:
        shutil.copyfile(src, dst)
        print(f"  已建立：knowledge/{src.name}  ← 請打開填寫")

print("\n=== 3. 環境檢查 ===")
v = sys.version_info
line(v >= (3, 8), "Python", f"{sys.version.split()[0]}（{sys.executable}）")
# OpenCode 裡的 AI 會直接打 `python ...`，所以 PATH 上的 python 必須能用
py_cmd = shutil.which("python")
stub = bool(py_cmd) and "WindowsApps" in py_cmd
works = False
if py_cmd and not stub:
    try:
        works = subprocess.run([py_cmd, "-c", "import sys"], capture_output=True, timeout=20).returncode == 0
    except Exception:
        works = False
line(works, "指令 python（給 AI 用）",
     py_cmd if works else "打 python 叫不到真正的 Python → AI 執行看板指令會失敗。請照 docs/01 的「把 Python 加到 PATH」處理"
     + (f"（目前指到 {sys.executable} 以外的 {py_cmd}）" if py_cmd else ""))
has_pptx = importlib.util.find_spec("pptx") is not None
line(has_pptx, "python-pptx（PPT 專員）", "已安裝" if has_pptx else "未安裝 → PPT 專員無法產生 pptx（需 pip install python-pptx，請先問 IT）")
for exe, who in [("ffmpeg", "影片專員合成"), ("ffprobe", "影片驗收長度")]:
    p = shutil.which(exe)
    line(True if p else None, f"{exe}（{who}）", p or "找不到 → 影片只能做到分鏡；驗收只檢查檔案大小")
for exe in ["opencode", "strata"]:
    p = shutil.which(exe)
    line(True if p else None, exe, p or "這個視窗找不到（如果你平常能用，代表裝在別的路徑，沒關係）")
has_phoenix = importlib.util.find_spec("phoenix") is not None
line(True if has_phoenix else None, "Arize Phoenix（選用）", "已安裝" if has_phoenix else "未安裝（選用，見 optional/phoenix）")
port = load_config().get("dashboard_port", 8765)
s = socket.socket()
try:
    s.bind(("127.0.0.1", port))
    line(True, "儀表板連接埠", f"{port} 可用")
except OSError:
    line(None, "儀表板連接埠", f"{port} 被占用（儀表板可能已開著；或改 board/config.json 的 dashboard_port）")
finally:
    s.close()

print("\n=== 4. 自動優化工程師（optimizer/）===")
subprocess.run([sys.executable, str(ROOT / "optimizer" / "optimizer.py"), "init"])
g = shutil.which("git")
line(True if g else False, "git（自動優化用）", g or "找不到 → 自動優化無法建立工作副本（請先安裝 Git for Windows）")

print("\n" + ("全部必要項目 OK。" if ok_all else "有「缺少」的項目，對應的專員會無法完成任務，其他功能照常可用。"))
print("下一步：雙擊 START_DASHBOARD.bat 開儀表板；在這個資料夾開 OpenCode，輸入 /週目標。")
print("自動優化：照 docs/05-自動優化工程師.md 的「第一次設定」做。")
