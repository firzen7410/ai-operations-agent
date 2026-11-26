# AI Operations Agent V2 架構與實作計畫

V2 從 **Analytics Service 的每日銷售時間序列 API** 開始。Dashboard、異常偵測、銷量預測、Agent 和週報共用同一套訂單狀態、金額與日期規則。第一個小任務確認後才進入實作。

## 實作進度

每日銷售 API、Dashboard、異常與排程、銷量預測與補貨、AI 執行中心及營運週報均已實作。Alembic head 為 `0008_weekly_reports`。異常與週報透過獨立指令執行，部署時由作業系統定期觸發。操作指令、規則門檻與端點請見 [README](readme.md#v2-營運異常預測執行中心與週報)。

Dashboard 暫時移除營運異常區塊與待處理異常指標。異常偵測、排程、API 和週報整合仍可使用。

AI 執行中心新增補貨優先清單。側欄顯示可用工具與本次 Token 用量，逐步追蹤從介面移除，執行紀錄可透過 API 查閱。

## Repository 與資料庫初始盤點

| 狀態 | 盤點結果 |
| --- | --- |
| 已完成、可用 | 商品管理、訂單查詢、指定區間銷售彙總、Groq Agent、三個唯讀工具、執行紀錄與依 Run ID 查詢。盤點時後端 47 項測試通過，包含本機 PostgreSQL 整合測試。Vite 建置與 Poetry 鎖檔檢查通過。 |
| 已有基礎，待擴充 | `sales.py` 可依商品彙總銷量與營收。`calculate_restock` 使用歷史日均銷量，可作為未來預測補貨的比較基準。Agent 已保存工具參數、結果和錯誤，追蹤尚缺 Provider、Model、Token Usage、單步耗時與歷史列表。 |
| 尚未實作 | 營運 Dashboard、定時異常偵測、獨立預測頁、可篩選的執行歷史、週報與 PDF／Excel 匯出。依賴尚未加入 Celery、Redis 或 APScheduler。 |
| 重用與重構 | 保留 Router、Pydantic Schema、Service 與 SQLAlchemy Session 的分工，把共用統計下移至 Analytics Service。現有 React、Vite、CSS、API client 和分頁元件可重用。前端目前以畫面狀態切換頁面，V2 再加入可直接開啟的頁面路由。 |

實際連線是 PostgreSQL `sales`，Alembic 版本為 `0004_stock_adjustment_review`，與 Repository head 一致。本機 SQLite `sales.db` 為 `0002_agent_audit`。後續 schema 變更應用 Alembic，並以 SQLite 副本驗證從舊版升級。庫存提案表保留歷史資料，Agent 提供唯讀查詢及補貨建議。 [資料模型](backend/app/models.py) · [Migration](backend/migrations/versions) · [啟動方式](readme.md)

截至 2026-11-19 的盤點，PostgreSQL 有 **5 個 SKU、50 筆訂單，其中 40 筆已完成**。完成訂單以台灣時間落在 2026-10-03 至 2026-11-15，44 天內有 22 個銷售日。各 SKU 有銷量的日數約為 9–16 天。現有資料適合驗證功能。30 天預測、季節性判斷與可靠的誤差評估需要更長的歷史資料。

## 後端分工與統計口徑

| 服務 | 責任 |
| --- | --- |
| Analytics | 產生營收、銷量、訂單數、時間序列、商品排行與庫存統計，供各頁面與 Agent 工具共用。 |
| Anomaly Detection | 執行確定性規則、去重、保存結果與管理處理狀態。 |
| Forecasting | 整理每日銷量、執行預測、回測與計算補貨建議。 |
| Agent | 延伸既有 Provider、Tool Registry 與 Orchestrator，提供工具調度、執行追蹤與歷史查詢。 |
| Reporting | 保存統計快照，生成與驗證 AI 摘要，並匯出既有報告。 |
| Background Jobs | 管理異常與週報的排程、任務領取、重試及失敗紀錄。 |

銷售統計沿用 `completed` 訂單與成交單價，金額以整數分計算。資料庫時間採 UTC，統計邊界使用 `Asia/Taipei`，起訖採 `[start, end)`。先用訂單時間篩選，再由後端彙總。今日成長率與昨日同一時刻比較，前期為零時顯示「無法比較」。 [現有銷售 Service](backend/app/services/sales.py) · [PostgreSQL 日期函式](https://www.postgresql.org/docs/current/functions-datetime.html)

## 四個主要頁面與 API

瀏覽器延用 `/api` 前綴，FastAPI Router 採現行命名。新的列表 API 延用 `limit`、`offset`、`items`、`total`。排序加上 ID 作為穩定的第二排序欄位。

| 頁面 | 主要功能與 API |
| --- | --- |
| 營運總覽 `/` | `GET /api/dashboard/summary` 回傳今日營收、今日銷量、總庫存、SKU 數、低庫存數和未處理異常數。`GET /api/analytics/sales` 支援區間、時／日／月／年及商品篩選，回傳銷量及營收序列。`GET /api/analytics/inventory` 提供庫存分布和低庫存排行。商品排行補齊熱銷與滯銷項目，商品明細沿用既有 API。異常使用 `GET /api/anomalies` 與 `PATCH /api/anomalies/{id}`。 |
| 銷量預測 `/forecasts` | 選商品與 7／14／30 天期間。`POST /api/forecasts` 建立預測，`GET /api/forecasts` 與 `GET /api/forecasts/{id}` 查閱。圖表區分實際銷量、預測與分界點，另顯示預測品質、庫存可支撐天數、可能缺貨日期及補貨量。 |
| AI 執行中心 `/agent` | 透過 `POST /api/agent/runs` 執行對話與補貨優先排序。側欄透過 `GET /api/agent/tools` 顯示工具，並呈現本次 Token 用量。`GET /api/agent/runs` 支援日期、狀態、工具、Provider 篩選與分頁，`GET /api/agent/runs/{id}` 提供詳細紀錄。 |
| 營運報告 `/reports` | `GET /api/reports` 查詢期間與狀態，`GET /api/reports/{id}` 讀取已保存的週報及週期比較，`GET /api/reports/{id}/export?format=pdf` 或 `?format=xlsx` 下載檔案。 |

商品與訂單管理列入次要導覽。系統設定可提供時區、模型及排程狀態。現有專案還沒有登入，本機 V2 以 Dashboard 為預設首頁。

前端共用 Layout、Sidebar、Header、Card、Table、Chart、日期篩選、分頁與載入／空白／錯誤／重試介面。圖表提供軸標籤、格式化 Tooltip、鍵盤操作與等價表格。正式畫面使用 API 資料，開發用 Mock 與示範資料明確標示。

圖表可評估 Recharts 的響應式容器，替代方案是使用原生 SVG 完成單一折線圖。多頁深連結可評估 React Router，替代方案是沿用現有導航並自行管理 History API。兩項依賴分別在對應小任務開始時確認。 [Recharts 響應式容器](https://recharts.github.io/en-US/api/ResponsiveContainer/)

## 模組設計

### 異常偵測

先比較前後兩個完整的 7 天區間，同時檢查銷量相對變化與絕對件數。前期為零時採件數門檻。庫存過低與缺貨風險使用實際庫存、近期銷售速度和可支撐天數。

`AnomalyEvent` 保存商品、類型、嚴重度、偵測時間、證據數值、偵測依據、處理狀態與 AI 摘要。每個商品與異常類型維持一筆有效事件，條件持續時更新同一筆，恢復正常後結案。未處理數量以尚未確認的事件計算。相同證據重用已保存的 AI 解釋，模型失敗時仍顯示事件及數值。

### 銷量預測與補貨

以 **14 個完整日的移動平均**作為首版基準。納入可觀察期間內的零銷量日，呈現資料涵蓋範圍與不足提示。有足夠樣本時，使用向前滾動的時間序列回測比較加權移動平均及指數平滑，記錄 MAE 和 WAPE。實際銷量總和為零時，WAPE 顯示不適用。 [時間序列交叉驗證](https://otexts.com/fpp3/toolbox.html#time-series-cross-validation)

`ForecastRun` 保存模型、資料期間、每日預測點與評估結果。需要跨預測查詢每日數值時再拆出 `ForecastResult`。若模型能提供可驗證的預測區間，再加到圖表。

補貨服務以 Python 計算 `max(0, ceil(交期內預測需求) + 安全庫存 − 可用庫存 − 已知在途量)`。現有模型記錄當前庫存，缺貨歷史與在途量標為未知。預估可支撐天數、可能缺貨日期與建議補貨量作為決策參考。

### Agent 執行追蹤與 Provider

延用 `LlmProvider` 介面、Groq 實作與 Mock 測試。新增可配置的 Provider 和 Model，將用量資訊與重送給模型的對話訊息分開。 [現有 Provider](backend/app/services/llm.py) · [Groq API](https://console.groq.com/docs/api-reference)

以 Alembic 擴充 `AgentRun` 的 Provider、Model、起訖時間與各輪 Token 用量，並擴充 `ToolExecution` 的單步耗時。舊資料未知欄位可顯示「未知」。列表提供概況，詳細 Trace 顯示工具順序、參數、結果、錯誤與最終回答。

保留白名單、Pydantic 驗證、6 次工具上限和逾時。保存 Trace 前遮罩密鑰、Authorization 及敏感資料，限制大型工具結果的儲存大小，摘要或截斷時加上標記。

### 營運週報與背景任務

先由作業系統排程啟動獨立 Python 任務入口，異常每天掃描，週報每週一彙整前一個完整週。PostgreSQL 以任務鍵和交易式領取防止重複執行，暫時性錯誤有限重試。需要多個 worker 或獨立佇列時，再評估 Celery／Redis。 [Celery 排程文件](https://docs.celeryq.dev/en/stable/userguide/periodic-tasks.html)

`WeeklyReport` 以 `(report_type, period_start, period_end)` 限制同一期間只有一份正式報告。先保存營收、銷量、訂單數、上週比較、排行、低庫存及異常快照，再由 LLM 生成摘要和建議。報告的數字直接來自這份快照，摘要失敗時仍可讀取和匯出統計。查閱歷史報告直接讀資料庫。

Excel 可用 `openpyxl` 產生帶有明確數值與文字類型的工作簿。PDF 可用 ReportLab 搭配可嵌入的繁體中文字型，替代方案是先提供瀏覽器列印版。 [openpyxl 文件](https://openpyxl.readthedocs.io/en/stable/tutorial.html) · [ReportLab 字型文件](https://docs.reportlab.com/reportlab/userguide/ch3_fonts/)

## 實作順序與驗收

| 順序 | 交付與驗收 |
| --- | --- |
| 1. 每日銷售 API | 以真實訂單回傳每日銷量與營收。驗證台灣午夜、零銷量日、取消／待處理排除及商品篩選。 |
| 2. Dashboard | 擴充到時／日／月／年，接上 KPI、圖表、庫存及排行。驗收日期切換、商品跳轉、空資料與 API 錯誤。 |
| 3. 異常與排程 | 先驗收四項 Python 規則，再接 PostgreSQL 事件、排程與 Dashboard 卡片。重跑同一批資料時驗證事件與 AI 解釋去重。 |
| 4. 預測與補貨 | 先驗收純 Python 演算法、資料不足及零銷量場景，再接 API、保存結果與圖表，加入分期間回測。 |
| 5. AI 執行中心 | 用 Alembic 擴充既有紀錄，再接歷史列表與 Trace。驗收工具耗時、Token 加總、遮罩、篩選與舊紀錄相容。 |
| 6. 營運週報 | 先驗收統計快照與同週去重，再接 AI 摘要、報告歷史及 PDF／Excel。模型失敗時仍可讀取統計。 |

### 第一個小任務

實作 `GET /api/analytics/sales` 的每日粒度。預計新增 `backend/app/api/analytics.py`、`backend/app/schemas/analytics.py`、`backend/app/services/analytics.py` 與 `backend/tests/test_analytics.py`，在 `backend/app/main.py` 掛載路由，並在 README 記錄驗收方式。

重用既有銷售條件。以 PostgreSQL 和 SQLite 測試相同輸入，確認台灣午夜歸屬、區間終點、零銷量日及商品篩選結果一致。
