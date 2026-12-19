# 分析自動化登記表（分析自動化專員只會執行這裡登記的指令）

> 把你公司已經完成的自動化流程登記在這裡。**沒登記的，專員不會執行。**
> 指令請先在命令提示字元手動跑過一次，確定可以用再登記。

## 共用設定
- Python 路徑：（例：C:\Users\sean.wang\anaconda3\python.exe）
- ANSYS 版本／執行檔：（例：C:\Program Files\ANSYS Inc\v251\...）
- PrePoMax 路徑：（例：D:\Tools\PrePoMax_zhTW\PrePoMax.exe）

## 摘要欄位（summary.json 一定要有的欄位）
| 欄位 | 意思 | 單位 | 從哪裡讀 |
|---|---|---|---|
| `max_stress_MPa` | 最大 Von Mises 應力 | MPa | （例：結果檔 result.csv 的 SEQV 最大值） |
| `max_disp_mm` | 最大總位移 | mm | （例：result.csv 的 USUM 最大值） |
| `safety_factor` | 安全係數 | — | （例：降伏強度 / max_stress_MPa） |
| `source` | 讀了哪些檔案 | — | 專員自動填 |
| `generated` | 產生時間 | — | 專員自動填 |

## 登記的案例

### 案例：（例：立柱靜態分析）
- 用途：（例：立柱在自重＋切削力下的應力與位移）
- 工作資料夾：（例：D:\Analysis\Column\）
- 指令：
  ```
  （例：python D:\Automation\column_static.py --model D:\Analysis\Column\model_B.step --out D:\Analysis\Column\B）
  ```
- 執行時間大約：（例：15 分鐘）
- 結果檔：（例：D:\Analysis\Column\B\result.csv）
- 成功的判斷：（例：回傳碼 0，且 result.csv 存在）
- 注意事項：（例：執行時不能開著 ANSYS Workbench）

### 案例：（再複製上面一段，登記下一個）
