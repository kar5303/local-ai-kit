# AI 主管工作區：所有 AI 共同規則

這份檔案會被 OpenCode 自動讀入，主管和每個專員都要遵守。

## 語言
- 一律用繁體中文回覆，技術名詞保留英文（例：Von Mises stress、mesh、subagent）。

## 只講有依據的事
- 判斷、數字、進度都必須來自：`board/`（看板）、`logs/`（執行紀錄）、`knowledge/`（使用者寫的規範）、或實際讀到的檔案。
- 沒有資料就直接說「沒有資料」，不要推測、不要估計、不要編數字。
- 引用時寫出來源，例如「T-005（board/tasks.json）」、「outputs/fea/B/summary.json 的 max_stress_MPa」。

## 工作區結構（相對於這個資料夾）
| 位置 | 用途 | 誰可以改 |
|---|---|---|
| `board/` | 任務、每週目標、專員名單 | 只能透過 `tools/board.py`、`tools/check.py`，不要直接編輯 |
| `logs/runs.jsonl` | 執行紀錄 | 只能透過 `tools/board.py log` |
| `logs/reports/` | 主管的晨會、週報 | 主管 |
| `knowledge/` | 使用者寫的風格、規範、自動化指令 | 只讀（使用者要求時才改） |
| `outputs/<專員>/` | 各專員的產出 | 對應的專員 |
| `optimizer/` | 自動優化工程師（24 小時循環程式、驗證關卡、給它的規則） | 只能透過 `optimizer/optimizer.py`；`optimizer/projects/*.json` 由 Sean 寫 |
| `logs/optimizer/<任務>/` | 自動優化每次的任務說明、AI 輸出、驗證報告、patch | `optimizer.py` 自動寫入 |

## 每個任務一定要留紀錄（儀表板靠這個監控）
開始時：
```
python tools/board.py log --task T-001 --agent ppt --event start --summary "開始美化週報"
```
完成交件時（附上產出路徑）：
```
python tools/board.py log --task T-001 --agent ppt --event finish --summary "完成 9 頁" --output outputs/ppt/W51週報_美化.pptx
```
做不下去時（寫清楚原因）：
```
python tools/board.py log --task T-001 --agent ppt --event fail --summary "缺 python-pptx 套件，無法產生 pptx"
```
- `--agent` 填自己的代號：`supervisor`、`ppt`、`fea`、`video`、`qa`。（`optimizer` 由程式自動記錄，其他 AI 不要用這個代號。）
- 專員不可以自己把任務改成「完成」。完成只能由 `tools/check.py` 自動驗收或 QA 判定。

## 不破壞使用者的檔案
- 不覆寫使用者的原始檔（簡報、分析模型、結果檔）。產出一律另存到 `outputs/`，檔名加 `_美化`、`_v2` 等。
- 不刪除任何檔案。

## 遇到困難
- 同一個步驟失敗 2 次就停止，用 `--event fail` 記錄原因並回報，不要換一堆方法亂試。
- 需要安裝套件或改系統設定時，停下來回報，由使用者決定（公司 IT 規定）。
