# -*- coding: utf-8 -*-
"""
黃金結果比對（golden test）：你的程式還沒有單元測試時，用這個當「必須通過」的驗證關卡。

做法：拿一組固定的輸入跑你的程式，把輸出跟「已確認正確的結果」（golden）比較。
數字允許很小的誤差（--rtol），文字必須完全一樣。只用 Python 內建功能。

用法（放在你專案裡，例如 checks/golden_check.py）：
  python checks/golden_check.py --run "python src/collect.py samples/case1 out/case1" \
      --compare out/case1/summary.csv golden/case1/summary.csv --rtol 1e-6

  可以寫多組 --compare；--run 也可以省略（只比較現有檔案）。
第一次建立 golden：用目前「確認正確」的版本跑一次，把輸出複製到 golden/ 資料夾並 commit。
記得把 golden/ 和這支檔案放進專案設定的 protected_paths，AI 才改不到。
"""
import argparse
import csv
import json
import math
import subprocess
import sys


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def same(a, b, rtol, atol):
    fa, fb = num(a), num(b)
    if fa is not None and fb is not None:
        return math.isclose(fa, fb, rel_tol=rtol, abs_tol=atol)
    return str(a).strip() == str(b).strip()


def cmp_csv(out, gold, rtol, atol):
    with open(out, encoding="utf-8-sig", newline="") as f:
        a = list(csv.reader(f))
    with open(gold, encoding="utf-8-sig", newline="") as f:
        b = list(csv.reader(f))
    errs = []
    if len(a) != len(b):
        errs.append(f"行數不同：{len(a)} vs golden {len(b)}")
    for i, (ra, rb) in enumerate(zip(a, b), 1):
        if len(ra) != len(rb):
            errs.append(f"第 {i} 行欄位數不同")
            continue
        for j, (x, y) in enumerate(zip(ra, rb), 1):
            if not same(x, y, rtol, atol):
                errs.append(f"第 {i} 行第 {j} 欄：{x} vs golden {y}")
    return errs


def cmp_json(out, gold, rtol, atol):
    errs = []

    def walk(x, y, path):
        if isinstance(y, dict):
            if not isinstance(x, dict):
                errs.append(f"{path}：型態不同")
                return
            for k in y:
                if k not in x:
                    errs.append(f"{path}.{k}：缺少")
                else:
                    walk(x[k], y[k], f"{path}.{k}")
        elif isinstance(y, list):
            if not isinstance(x, list) or len(x) != len(y):
                errs.append(f"{path}：清單長度不同")
                return
            for i, (p, q) in enumerate(zip(x, y)):
                walk(p, q, f"{path}[{i}]")
        elif not same(x, y, rtol, atol):
            errs.append(f"{path}：{x} vs golden {y}")
    with open(out, encoding="utf-8") as f:
        a = json.load(f)
    with open(gold, encoding="utf-8") as f:
        b = json.load(f)
    walk(a, b, "$")
    return errs


def cmp_text(out, gold):
    with open(out, encoding="utf-8", errors="replace") as f:
        a = f.read().splitlines()
    with open(gold, encoding="utf-8", errors="replace") as f:
        b = f.read().splitlines()
    return [f"第 {i} 行不同：{x!r} vs golden {y!r}" for i, (x, y) in enumerate(zip(a, b), 1) if x != y] + \
        ([f"行數不同：{len(a)} vs golden {len(b)}"] if len(a) != len(b) else [])


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", help="先執行這個指令產生輸出")
    ap.add_argument("--compare", nargs=2, action="append", metavar=("輸出檔", "golden檔"), required=True)
    ap.add_argument("--rtol", type=float, default=1e-6, help="數字的相對誤差（預設 1e-6）")
    ap.add_argument("--atol", type=float, default=1e-12, help="數字的絕對誤差")
    a = ap.parse_args()
    if a.run:
        r = subprocess.run(a.run, shell=True)
        if r.returncode != 0:
            print(f"FAIL：執行指令回傳碼 {r.returncode}")
            sys.exit(1)
    total = 0
    for out, gold in a.compare:
        try:
            if gold.lower().endswith(".csv"):
                errs = cmp_csv(out, gold, a.rtol, a.atol)
            elif gold.lower().endswith(".json"):
                errs = cmp_json(out, gold, a.rtol, a.atol)
            else:
                errs = cmp_text(out, gold)
        except FileNotFoundError as e:
            errs = [f"找不到檔案：{e.filename}"]
        total += len(errs)
        print(f"{'OK  ' if not errs else 'FAIL'} {out}  vs  {gold}" + (f"（{len(errs)} 處不同）" if errs else ""))
        for e in errs[:10]:
            print("     " + e)
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()
