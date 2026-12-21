# local-ai-kit

公司電腦用的本機 AI 套件（Strata + OpenCode，全部在本機執行）。

## ★ AI 主管工作區 → [`ai-supervisor/`](ai-supervisor/README.md)

一個 AI 主管幫你管理多個 AI 專員（PPT 美化、分析自動化、FEA 說明影片、品質檢查）：拆任務、派工、自動驗收、追每週目標、給方向建議，並有圖形化監控儀表板。

**新：自動優化工程師** → [`ai-supervisor/docs/05`](ai-supervisor/docs/05-自動優化工程師.md)
下班後 24 小時循環改進你的程式；改得好不好由程式驗收（測試、指標「改之前 vs 改之後」、修改範圍），通過的修改放在 `auto/T-xxx` branch 等你合併。

![儀表板](ai-supervisor/docs/img/dashboard-light.png)

開始：`git pull` → 雙擊 `ai-supervisor\SETUP.bat` → 看 [安裝與設定](ai-supervisor/docs/01-安裝與設定.md)。

---

## 其他內容

| 資料夾 | 內容 |
|---|---|
| `kit/` | 舊版 Ollama + Cline / Local Runner 設定（[建置流程](kit/建置流程.md)） |
| `local-runner-src/` | Local Runner VS Code 擴充套件原始碼 |

### 分析自動判斷（fea-evaluator）已移出
原本的 `fea-evaluator/`（FEA 結果自動評估、PrePoMax 自動化）已從主分支移除，完整保留在 [`archive/fea-evaluator`](https://github.com/kar5303/local-ai-kit/tree/archive/fea-evaluator) 分支。需要時：
```
git fetch origin archive/fea-evaluator
git checkout archive/fea-evaluator
```
