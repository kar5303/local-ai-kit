"""量執行時間：輸出 TIME=秒數（越小越好）。"""
import os
import random
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
from stats_tool import find_duplicates, moving_average, top_k  # noqa: E402

random.seed(0)
items = [random.randint(0, 1500) for _ in range(1600)]
data = [random.random() for _ in range(20000)]

t0 = time.perf_counter()
find_duplicates(items)
moving_average(data, 50)
top_k(data, 200)
print(f"TIME={time.perf_counter() - t0:.4f}")
