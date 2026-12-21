"""輸出測試數量（越多越好；用來防止 AI 刪掉測試）。"""
import os
import unittest

here = os.path.dirname(os.path.abspath(__file__))
suite = unittest.defaultTestLoader.discover(os.path.join(here, "tests"), top_level_dir=here)
print(suite.countTestCases())
