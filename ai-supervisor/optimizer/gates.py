# -*- coding: utf-8 -*-
"""
驗證關卡（gate）：用程式判斷「改得好不好」，不是 AI 自己說了算。

每個 gate 在專案設定檔（optimizer/projects/<名稱>.json）裡長這樣：
  {"name": "單元測試", "run": "python -m pytest -q", "type": "pass"}
      → 指令回傳碼 0 才算通過
  {"name": "警告數", "run": "python -m pyflakes src", "type": "metric",
   "measure": "lines", "better": "lower", "rule": "not_worse"}
      → 數一個數字，跟「改之前」比較

measure（數字怎麼取）：
  lines           輸出有幾行（例：警告清單 → 警告數）
  last_number     輸出裡最後一個數字
  regex:<樣式>    用正規表示式抓第一個括號裡的數字，例 regex:TIME=([0-9.]+)
rule（怎麼比）：
  not_worse       不能比原本差（可加 tolerance_pct 容許誤差，例：計時類設 5）
  improve         要比原本好 min_pct %（沒寫就是 > 0%）
better：lower（越小越好，預設）或 higher（越大越好）
repeat：跑幾次取中位數（計時類建議 3）
"""
import os
import re
import signal
import statistics
import subprocess
import sys
import time

IS_WIN = os.name == "nt"


def run_cmd(cmd, cwd, timeout_s, log_path=None, env=None, shell=None):
    """執行指令；超時會連同子程序一起結束（Windows 用 taskkill /T）。
    回傳 (returncode, output, seconds)。returncode=None 表示超時。"""
    if shell is None:
        shell = isinstance(cmd, str)
    full_env = dict(os.environ)
    full_env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    if env:
        full_env.update(env)
    kw = {}
    if IS_WIN:
        kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    t0 = time.time()
    p = subprocess.Popen(cmd, cwd=str(cwd), shell=shell, env=full_env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kw)
    try:
        out, _ = p.communicate(timeout=timeout_s)
        rc = p.returncode
    except subprocess.TimeoutExpired:
        if IS_WIN:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        else:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except Exception:
                p.kill()
        out, _ = p.communicate()
        rc = None
    text = decode(out or b"")
    if log_path:
        os.makedirs(os.path.dirname(str(log_path)), exist_ok=True)
        with open(log_path, "a", encoding="utf-8", newline="\n") as f:
            f.write(f"$ {cmd if isinstance(cmd, str) else ' '.join(map(str, cmd))}\n(cwd: {cwd})\n")
            f.write(text)
            f.write(f"\n[回傳碼 {rc if rc is not None else '超時'}，{time.time() - t0:.1f} 秒]\n\n")
    return rc, text, time.time() - t0


ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def decode(b):
    for enc in ("utf-8", "cp950", "cp936"):
        try:
            return ANSI.sub("", b.decode(enc))
        except UnicodeDecodeError:
            continue
    return ANSI.sub("", b.decode("utf-8", errors="replace"))


def measure(gate, output):
    how = gate.get("measure", "last_number")
    if how == "lines":
        return float(len([l for l in output.splitlines() if l.strip()]))
    if how.startswith("regex:"):
        m = re.search(how[6:], output)
        if not m:
            raise ValueError(f"輸出裡找不到 {how[6:]}")
        return float(m.group(1))
    nums = re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", output)
    if not nums:
        raise ValueError("輸出裡沒有數字")
    return float(nums[-1])


def run_gate(gate, cwd, timeout_s, log_path):
    """跑一個 gate，回傳 {"name","type","ok","value","detail"}。
    pass 類：ok = 回傳碼 0。metric 類：value = 數字（之後再跟原本比較）。"""
    repeat = max(1, int(gate.get("repeat", 1)))
    kind = gate.get("type", "pass")
    values, rcs, tail = [], [], ""
    for _ in range(repeat):
        rc, out, secs = run_cmd(gate["run"], cwd, timeout_s, log_path)
        rcs.append(rc)
        lines = [l for l in out.strip().splitlines() if l.strip()]
        tail = lines[-1][:160] if lines else ""
        if rc is None:
            return {"name": gate["name"], "type": kind, "ok": False, "value": None,
                    "detail": f"超過 {timeout_s // 60} 分鐘沒跑完"}
        if kind == "metric":
            if gate.get("must_exit_zero", False) and rc != 0:
                return {"name": gate["name"], "type": kind, "ok": False, "value": None,
                        "detail": f"回傳碼 {rc}：{tail}"}
            try:
                values.append(measure(gate, out))
            except ValueError as e:
                return {"name": gate["name"], "type": kind, "ok": False, "value": None, "detail": str(e)}
    if kind == "pass":
        ok = all(r == 0 for r in rcs)
        return {"name": gate["name"], "type": kind, "ok": ok, "value": None,
                "detail": ("通過" if ok else f"沒通過（回傳碼 {rcs[-1]}）") + (f"：{tail}" if tail else "")}
    v = statistics.median(values)
    return {"name": gate["name"], "type": kind, "ok": True, "value": v,
            "detail": f"數值 {fmt(v)}" + (f"（{repeat} 次中位數）" if repeat > 1 else "")}


def fmt(v):
    if v is None:
        return "—"
    return f"{v:.0f}" if float(v).is_integer() else f"{v:.4g}"


def change_pct(gate, before, after):
    """正數 = 變好的百分比。"""
    if before in (None, 0):
        if after == before:
            return 0.0
        lower = gate.get("better", "lower") == "lower"
        return 100.0 if (after < before if lower else after > before) else -100.0
    diff = (before - after) if gate.get("better", "lower") == "lower" else (after - before)
    return 100.0 * diff / abs(before)


def compare(gate, base, after, improve_req=None):
    """metric 類：拿改後的數值跟改前比。improve_req = 這個任務要求改善的百分比（None 表示只要求不變差）。
    回傳 (ok, 說明)。"""
    b, a = base.get("value"), after.get("value")
    if a is None:
        return False, after.get("detail", "沒有數值")
    pct = change_pct(gate, b, a)
    arrow = f"{fmt(b)} → {fmt(a)}（" + ("不變" if abs(pct) < 0.05 else f"{'改善' if pct > 0 else '變差'} {abs(pct):.1f}%") + "）"
    rule = gate.get("rule", "not_worse")
    need = improve_req
    if need is None and rule == "improve":
        need = float(gate.get("min_pct", 0))
    if need is not None:
        ok = pct > need if need == 0 else pct >= need
        return ok, arrow + ("" if ok else ("，要求要比原本好" if need == 0 else f"，要求至少改善 {need:g}%"))
    tol = float(gate.get("tolerance_pct", 0))
    ok = pct >= -tol
    return ok, arrow + ("" if ok else "，不可以變差" + (f"超過 {tol:g}%" if tol else ""))


def describe_rule(gate, improve_req=None):
    if gate.get("type", "pass") == "pass":
        return "必須通過（回傳碼 0）"
    word = "越小越好" if gate.get("better", "lower") == "lower" else "越大越好"
    need = improve_req if improve_req is not None else (
        float(gate.get("min_pct", 0)) if gate.get("rule") == "improve" else None)
    if need is not None:
        return f"{word}，要比原本好" + (f" {need:g}% 以上" if need else "")
    tol = float(gate.get("tolerance_pct", 0))
    return f"{word}，不可以變差" + (f"（容許 {tol:g}% 誤差）" if tol else "")


if __name__ == "__main__":
    sys.exit("這是 optimizer 的內部模組，請執行 optimizer.py")
