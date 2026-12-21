# AI 主管工作區（Strata + OpenCode，全部本機執行）

一個「AI 主管」幫你管理多個 AI 專員：拆任務、派工、驗收、追進度、給方向建議。
另外有一位 **24 小時循環的「自動優化工程師」**：你下班後持續改進你的程式，改得好不好由程式驗收，通過的修改放在 branch 等你合併 → [docs/05](docs/05-自動優化工程師.md)。
你可以在一個圖形化儀表板上看到每個專員現在在做什麼、有沒有做好。

![儀表板](docs/img/dashboard-light.png)

## 架構

```mermaid
flowchart TD
    S[你 Sean] -->|/週目標 /派工 /晨會 /建議| M[主管 supervisor]
    M -->|派工| P[PPT 美化 ppt]
    M -->|派工| F[分析自動化 fea]
    M -->|派工| V[影片製作 video]
    M -->|驗收判讀| Q[品質檢查 qa]
    P & F & V & Q -->|開始・交件・失敗| L[(看板 board/ + 紀錄 logs/)]
    M -->|tools/check.py 自動驗收| L
    L --> D[監控儀表板 START_DASHBOARD.bat]
    K[knowledge/ 你寫的規範] -.-> M & P & F & V & Q
    S -->|/優化| M
    M -->|optimizer.py add| L
    L -->|24 小時循環拿任務| O[自動優化工程師<br/>optimizer/START_OPTIMIZER.bat]
    O -->|改程式・在副本上| G[(你的 git 專案<br/>branch auto/T-xxx)]
    O -->|驗證關卡：改之前 vs 改之後| L
```

- **主管不憑感覺判斷**：每個任務建立時就寫好「自動檢查」（檔案有沒有產生、pptx 幾頁、summary.json 欄位齊不齊、影片長度…），交件後由 `tools/check.py` 檢查。不通過自動退回，失敗 3 次標成「卡住」等你處理。
- **自動優化由程式驗收**：每輪先量原始程式、AI 改完再量一次比較；改到測試或驗收腳本、改太多、測試變少、變慢都會被擋下，AI 說什麼都不算。你的 `main` 只有你執行 `accept --merge` 才會變。
- **全部 AI 共用一張 GPU**：所有角色都是你那顆 Strata 模型換不同的指示，預設一次只派一個專員。
- **不用 Docker、不用 pip 安裝**：看板、驗收、儀表板只用 Python 內建功能。
- **已用 OpenCode 1.19.6 實測**：派工、權限、紀錄、驗收、儀表板整條流程都跑過，見 [驗證紀錄](docs/驗證紀錄.md)。

## 5 步驟開始

| 步驟 | 做什麼 | 說明 |
|---|---|---|
| 1 | `git pull` 拿到最新版 | |
| 2 | 雙擊 `SETUP.bat` | 建立看板、複製規範範本、檢查環境 → [docs/01](docs/01-安裝與設定.md) |
| 3 | 填寫 `knowledge/` 裡的 4 個檔案 | 至少先填 `ppt-style.md` 和 `fea-automation.md` |
| 4 | 雙擊 `START_DASHBOARD.bat` | 開啟監控儀表板 → [docs/03](docs/03-監控儀表板.md) |
| 5 | 在這個資料夾開 OpenCode，輸入 `/週目標` | 開始使用 → [docs/02](docs/02-日常使用.md) |

想先看儀表板長什麼樣子：雙擊 `START_DASHBOARD_DEMO.bat`（範例資料，不會動到你的看板）。

## 指令一覽（在 OpenCode 輸入）

| 指令 | 什麼時候用 | 例子 |
|---|---|---|
| `/週目標` | 每週一 | `/週目標 這週要把立柱 B、C 分析跑完，週報簡報要美化` |
| `/晨會` | 每天早上 | `/晨會` |
| `/派工` | 有新工作 | `/派工 把 D:\週報\W52.pptx 依我的風格美化` |
| `/驗收` | 想手動驗收某個任務 | `/驗收 T-005` |
| `/進度` | 隨時 | `/進度` |
| `/建議` | 需要方向建議 | `/建議 下個月要先做哪個機型` |
| `/週報` | 每週五 | `/週報` |
| `/優化` | 想讓自動優化工程師改進某支程式 | `/優化 demo 專案的 moving_average 太慢，結果不能變，至少快 10%` |

## 資料夾

| 位置 | 內容 | 上傳 GitHub？ |
|---|---|---|
| `.opencode/agents/` | 主管與 4 個專員的指示 | 是 |
| `.opencode/commands/` | 上面那些 `/` 指令 | 是 |
| `AGENTS.md` | 所有 AI 共同規則 | 是 |
| `tools/` | 看板、驗收、環境檢查（Python） | 是 |
| `dashboard/` | 監控儀表板 | 是 |
| `knowledge/_範本/` | 規範檔範本 | 是 |
| `knowledge/*.md`、`knowledge/templates/` | **你填的規範與簡報範本** | **否** |
| `board/`、`logs/` | **任務、目標、執行紀錄、報告** | **否** |
| `outputs/` | **專員的產出** | **否** |
| `optional/phoenix/` | 選用：呼叫層級的追蹤工具 | 是 |
| `optimizer/` 的程式、規則、範本 | 自動優化工程師（`optimizer.py`、`opencode/agents/optimizer.md`、`_範本/`） | 是 |
| `optimizer/projects/`、`config.json`、`state/`、`work/`、`logs/optimizer/` | **你的專案設定、工作副本、每次的紀錄** | **否** |

這個 repo 是公開的，所以公司資料（看板、紀錄、產出、你填的規範）已設定為不上傳。

## 文件
- [00 概念說明：agent、command、skill 差在哪，這套怎麼組成](docs/00-概念說明.md)
- [01 安裝與設定](docs/01-安裝與設定.md)
- [02 日常使用（含範例輸入）](docs/02-日常使用.md)
- [03 監控儀表板怎麼看](docs/03-監控儀表板.md)
- [04 新增專員、自動檢查、疑難排解](docs/04-自訂與疑難排解.md)
- [05 自動優化工程師：24 小時循環、驗證關卡、把你的程式加進來](docs/05-自動優化工程師.md)
- [選用：Arize Phoenix](optional/phoenix/README.md)
- [驗證紀錄：測了什麼、還沒測什麼](docs/驗證紀錄.md)
