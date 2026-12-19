# 選用：Arize Phoenix（看每一次 AI 呼叫的細節）

內建儀表板看的是「任務層級」：誰在做什麼、有沒有通過驗收。
Phoenix 看的是「呼叫層級」：每一次模型呼叫、每一個工具呼叫花多久、輸入輸出是什麼。兩個可以同時用。

> 不需要 Docker，但安裝時要從網路下載 pip 和 npm 套件。公司若擋這些來源就先不要用，內建儀表板已經夠用。
> OpenCode 的 OpenTelemetry 功能目前標示為 experimental，版本更新可能改變設定方式。

## 步驟

### 1. 安裝並啟動 Phoenix
```
pip install arize-phoenix
phoenix serve
```
- 最新版需要 Python 3.11 以上（`python --version` 確認）
- 啟動後瀏覽器開 `http://localhost:6006`
- Phoenix 會在 `localhost:4317` 接收 trace（gRPC）

### 2. 讓 OpenCode 送出 trace
在全域設定 `%USERPROFILE%\.config\opencode\opencode.json` 加上（和原本的內容合併，這是 plugin 官方說明的寫法）：
```json
{
  "plugins": ["@devtheops/opencode-plugin-otel"]
}
```
- 第一次啟動 OpenCode 時會從 npm 下載這個 plugin
啟動 OpenCode 前，在同一個命令提示字元設定：
```
set OPENCODE_ENABLE_TELEMETRY=1
set OPENCODE_OTLP_ENDPOINT=http://localhost:4317
set OPENCODE_OTLP_PROTOCOL=grpc
opencode
```
- endpoint 一定要含 `http://`，只寫 `localhost:4317` 會被拒絕
- 預設協定就是 grpc、預設位址就是 localhost:4317，和 Phoenix 對得上
- plugin 名稱與環境變數以 plugin 官方說明為準：https://github.com/devtheops/opencode-plugin-otel

### 3. 確認
在 OpenCode 問主管一個問題，回到 Phoenix 網頁，應該會看到新的 trace。

## 尚未在公司電腦實測
這個組合是依照 Phoenix 與 plugin 的官方文件整理的，連接埠與協定兩邊對得上，但還沒在你的電腦跑過。第一次請照上面步驟測試，有問題把錯誤訊息貼給我。
