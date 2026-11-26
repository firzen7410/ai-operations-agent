# AI Operations Agent

## 開發環境

需要 Python 3.12 與 Poetry 2。在專案根目錄執行：

```powershell
poetry install
poetry run python --version
```

`poetry.toml` 將虛擬環境設在專案根目錄的 `.venv`。`poetry.lock` 固定安裝版本，預設也會安裝開發測試套件。

## 初始化 SQLite 與啟動 API

本機預設使用專案根目錄下的 SQLite 檔案 `sales.db`。若已有 `.env`，請確認其中的 SQLite 設定為 `DATABASE_URL=sqlite:///./sales.db`。後端與初始化腳本都以專案根目錄解析 SQLite 的相對路徑。

在專案根目錄執行：

```powershell
poetry run python -m backend.scripts.init_db
poetry run uvicorn backend.app.main:app --reload
```

在另一個 PowerShell 視窗送出請求：

```powershell
curl.exe -i http://127.0.0.1:8000/health
```

預期收到 HTTP `200 OK` 與 `{"status":"ok"}`。健康檢查用來確認應用程式能接收請求。瀏覽 `http://127.0.0.1:8000/docs` 可透過 Swagger UI 試送請求。

若手邊仍有舊版 `operations.db`，先關閉使用它的 API 和 SQLite 檢視器。若 `sales.db` 尚未存在，可直接將舊檔更名為 `sales.db`，並更新任何指向舊檔名的 `DATABASE_URL`。

### Alembic Migration

`init_db` 會顯示本次連線的資料庫和目前的 Alembic revision。空白資料庫可直接初始化。若是尚未加入版本管理的 SQLite，請先備份，再執行同一個指令。它會比對歷史結構，登記相符的版本並升級至目前版本。結構比對失敗時，指令會停止並保留原資料。

完成首次初始化後，可以使用這些指令查詢版本及套用後續 migration：

```powershell
poetry run alembic current
poetry run alembic history
poetry run alembic upgrade head
```

之後修改 ORM 時，從已升到 `head` 的開發資料庫產生 revision，再先檢查產出的變更，尤其是 SQLite 的欄位或約束異動。

```powershell
poetry run alembic revision --autogenerate -m "describe schema change"
```

### 使用 PostgreSQL

要使用 PostgreSQL，請先建立名為 `sales` 的資料庫。接著將專案根目錄 `.env` 裡的 `DATABASE_URL` 改為下列格式，並填入 PostgreSQL 的使用者名稱與密碼。

```dotenv
DATABASE_URL=postgresql+psycopg://db_user:replace_me@127.0.0.1:5432/sales
```

若密碼含有 `@`、`#` 等 URL 保留字元，請先做百分比編碼。設定後，使用相同的 Alembic revision 初始化 PostgreSQL，再啟動 API：

```powershell
poetry install
poetry run alembic upgrade head
poetry run alembic current
poetry run uvicorn backend.app.main:app --reload
```

完成 migration 後，可依下方「載入模擬資料」的步驟填入測試資料。若要沿用 SQLite 的既有資料，需要另行搬移。

## Phase 1 API

| 方法與路徑 | 用途 |
| --- | --- |
| `POST /products` | 新增商品 |
| `GET /products` | 依 `name`、`sku`、`min_stock`、`max_stock`、`stock_below` 篩選 |
| `GET /products/{product_id}` | 查詢商品 |
| `PATCH /products/{product_id}` | 修改指定欄位 |
| `DELETE /products/{product_id}` | 刪除商品，若已有訂單明細引用則回傳 `409` |
| `POST /orders` | 建立模擬訂單及明細 |
| `GET /orders` | 依 `product_id`、`product`、`status`、`start`、`end` 查詢，回傳各筆商品與數量，以及整批結果的訂單數和收入 |
| `GET /orders/{order_id}` | 查詢訂單與明細，包含商品名稱、SKU、ID、數量與成交單價 |
| `GET /sales/summary` | 依必要的 `start`、`end` 統計銷量與金額，可另指定 `product_id` |

- 商品和訂單列表可用 `limit` 與 `offset` 分頁。商品名稱使用子字串搜尋，SKU 使用區分大小寫的精確比對。庫存上下限包含邊界，`stock_below` 為嚴格小於。
- 訂單的 `items` 由 `product_id` 與 `quantity` 組成，每個商品在一張訂單出現一次。訂單和明細同一筆交易儲存，成交單價取自建立時的商品價格。模擬訂單的建立不扣庫存。
- 訂單查詢頁以商品名稱和 SKU 列出選項，並傳送所選的 `product_id`。API 的 `product` 也支援商品名稱子字串或完整 SKU。符合條件的訂單會回傳其全部商品。商品名稱及 SKU 取自目前商品資料，成交單價沿用訂單建立時的價格。
- 訂單列表的 `revenue` 為所有符合篩選條件的已完成訂單收入，不受分頁影響。選擇商品時，收入按符合條件的整張訂單加總。
- 金額採單一幣別、小數兩位，以最小貨幣單位的整數儲存，API 回傳十進位字串。
- 銷售額為明細成交單價乘以數量的總和，僅計入 `completed`，另有 `pending`、`cancelled` 兩種狀態。日期時間請帶時區，統一轉成 UTC，區間為 `[start, end)`。

## V2 營運總覽

啟動後開啟 `http://127.0.0.1:5173/`。營運總覽顯示台灣時間的今日營收、件數與完成訂單數，以及目前庫存、SKU 和低庫存數。銷售趨勢可按時、日、月、年查看，並切換銷量與營業額。日期選擇器包含所選結束日。庫存分布、低庫存、熱銷、低銷量與庫存明細都讀取目前連線的資料庫，排行和明細可點商品名稱跳到商品管理。

| 方法與路徑 | 用途 |
| --- | --- |
| `GET /dashboard/summary` | 今日銷售、目前庫存和待處理異常 KPI。 |
| `GET /analytics/sales` | 接收帶時區的 `start`、`end`，可指定 `product_id` 與 `granularity=hour\|day\|month\|year`。預設每日，最多 366 個時間點。 |
| `GET /analytics/inventory` | 回傳庫存分布及庫存少於 10 件的前 5 筆商品。 |
| `GET /analytics/sales/rankings` | 以指定區間的銷量排序。熱銷榜含實際有銷量的商品，低銷量榜含區間內零銷量商品。 |

API 回傳 UTC 的時間點起訖。時、日、月、年分組以 `Asia/Taipei` 定義，邊界時間點只統計實際指定的查詢範圍，區間內的空點回傳零。圖表可用滑鼠懸停或方向鍵查看，也可展開資料表。

每日銷售 API 範例：

```powershell
curl.exe "http://127.0.0.1:8000/analytics/sales?start=2026-11-17T16:00:00Z&end=2026-11-20T16:00:00Z"
```

## V2 營運異常、預測、執行中心與週報

從專案根目錄套用 Alembic migration，再啟動既有後端與前端。

```powershell
poetry run alembic upgrade head
poetry run python -m backend.scripts.run_jobs
```

此指令掃描今日的異常，並產生前一個完整週的週報。也能加上 `--kind anomalies` 或 `--kind reports` 單獨執行。異常的銷售窗口以執行日的台灣午夜為截止，週報區間以週一午夜至下週一午夜為準，結束時間不含。異常區塊目前暫停在 Dashboard 顯示，仍可透過 API 查閱紀錄，營運週報也會呈現當週事件。無 Groq 連線時仍會保存規則結果及統計快照。

### 定期執行

Windows 工作排程器可新增一項工作，設定每 15 分鐘執行一次，程式填 `poetry.exe` 的完整路徑，引數填 `run python -m backend.scripts.run_jobs`，「開始位置」填專案根目錄。Linux 部署可在 cron 設定同頻率的指令。排程程序與 Web 服務各自啟動，共用相同的 `DATABASE_URL`。若 Poetry 不在排程程序的 PATH，可執行專案 `.venv` 內的 Python 並傳入同一個模組。

任務以類型和台灣日曆期間去重，由資料庫原子領取，執行者保有可續期的十分鐘租約。失敗最多嘗試三次，等待五分鐘、十分鐘後可由下次排程領取。已有週報的跨週重試沿用既有快照。首次啟用會產生最近一週的週報，已累積的異常則由每日掃描逐步建立。任務狀態保存在 `background_jobs`。

### 異常規則

| 類型 | 觸發條件 |
| --- | --- |
| 銷量異常增加 | 近七天比前七天至少多賣 5 件，增幅至少 50%。前期零件時，以至少 5 件判定。 |
| 銷量異常下降 | 近七天至少少賣 5 件，降幅至少 50%。 |
| 低庫存 | 庫存少於 10 件，零庫存列為高嚴重度。 |
| 缺貨風險 | 近七天至少銷售 5 件，銷速較前期提高至少 25%，且庫存可支撐至多七天。前期零件時沿用最低銷量門檻。 |

每種異常在同一商品上只會由一筆未結案事件追蹤。可透過 `PATCH /anomalies/{event_id}` 標為已確認或移回待處理，條件解除時由掃描結案。LLM 根據規則和證據生成定性建議，相同事件的證據未變時重用已保存的解釋。

### 預測與補貨

在「銷量預測」選商品、預測天數、供應商交期和安全庫存。模型以最近 14 個完整日的移動平均為基準，納入觀察範圍內的零銷量日，最多讀取 90 日。資料不足時顯示警告。資料足夠時，使用滾動起點比較移動平均、加權移動平均與指數平滑在 7／14／30 天的 MAE 和 WAPE。實際總銷量是零時，WAPE 顯示不適用。

補貨建議為交期內的預測需求向上取整，加安全庫存，扣掉目前庫存與已知在途量，再取與零的較大值。目前庫存取自生成時的商品資料，在途量、缺貨歷史和季節性未納入。預估缺貨日是預測會耗盡庫存的台灣日曆日。

### AI 執行中心與週報匯出

「AI 執行中心」在對話旁顯示目前可用的工具及最近一次提問的輸入、輸出與總 Token 用量。用量取自模型供應商的回報，部分請求缺少數字時會標示為小計。執行歷史可依日期、狀態、工具及 Provider 篩選，並查看各筆 Token 用量。逐步工具紀錄可透過 Run ID 從 API 查閱。

可在 AI 執行中心輸入「交期 10 天、安全庫存 5 件，幫我列出最急著補貨的 3 個商品。」後端以最近 14 個完整台灣日的銷售與目前庫存計算，依到貨前缺貨風險、預估缺貨日及交期內缺口排序。結果列出假設、順位、缺口及建議補貨量。資料少於 14 天會列為待補充，近期零銷量商品另外統計。在途量與季節性未納入估算。

「營運報告」讀取已保存的週報。每期保留單一統計快照，提供本週與上週比較、每日銷售、商品排行、生成時庫存、異常與 AI 摘要。PDF 和 Excel 從保存的快照匯出，PDF 使用支援 Adobe-CNS1 的檢視器替換繁體中文字型，也可用頁面上的列印功能。Excel 將商品名等外部文字當成文字儲存。

| 方法與路徑 | 用途 |
| --- | --- |
| `GET /anomalies`、`PATCH /anomalies/{event_id}` | 查詢與確認異常事件 |
| `POST /forecasts`、`GET /forecasts`、`GET /forecasts/{run_id}` | 產生預測與讀取歷史 |
| `GET /agent/tools` | 列出 Agent 目前可使用的工具與用途 |
| `GET /agent/runs`、`GET /agent/runs/{run_id}` | 搜尋執行歷史與取得追蹤 |
| `GET /reports`、`GET /reports/{report_id}` | 讀取週報列表與詳細統計 |
| `GET /reports/{report_id}/export?format=pdf` 或 `format=xlsx` | 下載指定週報 |

## 載入模擬資料

seed 指令依 `DATABASE_URL` 寫入目前選定的資料庫，本機可使用 SQLite 的 `sales.db` 或 PostgreSQL 的 `sales`。先完成該資料庫的 migration，再於專案根目錄執行指令。商品與訂單表皆為空時才會載入資料。固定 `--seed` 與 `--as-of` 可重現同一批 5 筆商品與 50 筆訂單。

```powershell
poetry run python -m backend.scripts.seed --seed 42 --as-of 2026-11-18
curl.exe "http://127.0.0.1:8000/products?stock_below=10"
curl.exe "http://127.0.0.1:8000/sales/summary?start=2026-10-19T00:00:00Z&end=2026-11-18T00:00:00Z"
```

## 執行測試

```powershell
poetry run python -m pytest backend/tests
```

PostgreSQL 整合測試需要在目前終端機提供 `TEST_POSTGRES_URL`，建議使用專用測試資料庫。連線帳號須能建立 schema。測試在獨立 schema 內套用 migration，並使用模擬 LLM 驗證 API，結束後回滾整筆交易。未提供測試連線時，pytest 會略過這一組。

```powershell
$env:TEST_POSTGRES_URL = Read-Host "輸入 PostgreSQL 測試連線字串"
poetry run python -m pytest backend/tests/test_postgresql.py
```

## Groq 連線測試

在專案根目錄的 `.env` 設定 `GROQ_API_KEY`，或透過環境變數提供。接著執行：

```powershell
poetry run python -m backend.scripts.test_groq
```

腳本預設透過 Groq 的 Chat Completions API 呼叫 `openai/gpt-oss-20b`，送出一句提示並印出模型回覆。可透過 `--model` 指定其他模型。

## Phase 2 AI Agent MVP

Agent 使用 `agent_runs` 和 `tool_executions` 資料表，由 Alembic 的 `0002_agent_audit` revision 建立。

```powershell
poetry run python -m backend.scripts.init_db
poetry run uvicorn backend.app.main:app --reload
```

在另一個終端機啟動 React 介面。前端使用 React 19 與 Vite 6，支援目前開發環境的 Node.js 20.16。

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

開啟 `http://127.0.0.1:5173`。可以點選補貨問題、送出後查看回覆、補貨明細與工具紀錄。若要重現既有 seed 的結果，可問「找出 2026-10-19T00:00:00Z 至 2026-11-18T00:00:00Z，庫存低於 10 且銷量超過 20 件的商品，提供補貨建議」。商品頁可搜尋、新增、編輯與刪除，訂單頁可依狀態、日期篩選並查看明細。

後端從 `.env` 或環境變數讀取 `GROQ_API_KEY` 和選填的 `GROQ_MODEL`（預設 `openai/gpt-oss-20b`）。Vite 將同源的 `/api` 請求轉發至本機 FastAPI。驗證正式前端建置可在 `frontend/` 執行 `npm.cmd run build`。

### 工具與執行紀錄

| API | 用途 |
| --- | --- |
| `POST /agent/runs` | 接收 `{"message":"…"}`，同步執行一次獨立提問並回傳 HTTP `201` 與執行結果。可從 `status` 判斷是否成功。 |
| `GET /agent/tools` | 列出 Tool Registry 的工具名稱、顯示名稱和用途。 |
| `GET /agent/runs/{run_id}` | 依 UUID 查詢已儲存的執行狀態、回覆與工具紀錄。 |

FastAPI 將請求交給 Orchestrator。Groq 傳回結構化的工具呼叫，由 Tool Registry 比對白名單並使用 Pydantic 驗證參數。Agent 工具提供唯讀查詢和補貨建議。Orchestrator 持續把工具結果送回模型，直到取得最終答覆、遇到錯誤或達到執行上限。每次最多呼叫 6 個工具，單次 Groq 請求的 HTTP 逾時最多為 15 秒，整體流程以 60 秒為執行預算。

| 工具 | 用途 |
| --- | --- |
| `get_low_stock_products` | 查出庫存嚴格小於指定閾值的商品。 |
| `get_sales_summary` | 查詢指定期間的已完成訂單銷量與銷售額，可依商品篩選。 |
| `get_sales_trend` | 以台灣時間查詢銷售時間序列，可用 SKU、完整商品名稱或 ID 篩選。 |
| `get_sales_growth` | 將商品依銷量增幅排序，比較前一個等長區間，排除前期零銷量的商品。 |
| `calculate_restock` | 可結合庫存與歷史銷量條件。建議量為 `max(0, ceil(日均銷量 × 提前期) + 安全庫存 − 目前庫存)`，預設提前期 14 天、安全庫存 5 件。 |
| `prioritize_restock` | 使用近 14 個完整日的銷量計算跨商品的補貨順位。預設交期 7 天、安全庫存 5 件、顯示 3 筆，最多 10 筆。 |

Agent 將每次提問、最終回覆和工具執行存到設定的資料庫。工具紀錄包括驗證後的參數、結果、狀態與錯誤摘要。敏感值會遮罩，超過 32 KiB 的工具結果只保存截斷標記與原大小。此 MVP 供本機開發使用，API 尚無登入與權限控制。

要調整庫存，請到「商品管理」找到商品，按「編輯」，修改庫存後儲存。
