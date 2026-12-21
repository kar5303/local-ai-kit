"""統計小工具（示範用：寫法故意很慢，讓 AI 有東西可以優化）。"""


def find_duplicates(items):
    """回傳出現超過一次的元素（依第一次出現的順序）。"""
    result = []
    for i in range(len(items)):
        for j in range(len(items)):
            if i != j and items[i] == items[j] and items[i] not in result:
                result.append(items[i])
    return result


def moving_average(data, window):
    """長度為 window 的移動平均。"""
    if window <= 0:
        raise ValueError("window 必須 > 0")
    out = []
    for i in range(len(data) - window + 1):
        total = 0
        for j in range(i, i + window):
            total += data[j]
        out.append(total / window)
    return out


def top_k(data, k):
    """最大的 k 個數（由大到小）。"""
    result = []
    remaining = list(data)
    for _ in range(min(k, len(remaining))):
        m = max(remaining)
        result.append(m)
        remaining.remove(m)
    return result
