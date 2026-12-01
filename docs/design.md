# Daigou-desk 系統設計

本文件以 [requirement.md](requirement.md) 為設計依據。以下為供確認的技術方案，開發前先釐清會影響該階段的營運規則。

## 系統架構

商城與管理後台共用 React／Vite 應用，以同源 `/api` 呼叫 FastAPI。路由層驗證請求及角色，服務層處理下單和付款規則，SQLAlchemy 與 Alembic 負責資料存取與遷移。外部登入與付款結果由 FastAPI 驗證。以下為 Demo 目標架構，Google／LINE 與綠界串接仍屬規劃。

```mermaid
flowchart LR
    Customer["客戶"] --> Shop["React 商城"]
    Admin["管理者"] --> Console["React 管理後台"]
    Shop -->|同源 API 與工作階段| API["FastAPI 路由與權限"]
    Console -->|同源 API 與工作階段| API
    API --> Services["帳號、商品、訂單、付款服務"]
    Services --> DB[("SQLAlchemy／SQLite 或 PostgreSQL")]
    Services --> Images[("商品圖片檔案儲存")]
    Services -->|交換授權碼、驗證身分| OIDC["Google／LINE"]
    Services -->|建立付款交易| Payment["綠界"]
    Shop -->|導向付款頁| Payment
    Payment -->|後端付款通知| API
    API --> Agent["既有營運與 AI Agent"]
    Agent --> DB
```

## 需求與設計對應

| 設計 | 對應需求 | 方案與主要影響範圍 |
| --- | --- | --- |
| D-01 | R-01 | 在既有 FastAPI 與 SQLAlchemy 架構加入帳號、管理者及客戶角色。第三方身份驗證完成後建立同站工作階段，開發測試可使用預建身份。後端統一執行角色檢查，管理商品、查詢全店訂單、既有營運與 Agent 入口均納入後台權限。Cookie 使用 HttpOnly、依部署啟用 Secure，並為寫入請求設計 CSRF 防護。 |
| D-02 | R-02、R-03、R-04 | 沿用商品模型與服務，供貨類型獨立於商品分類。商城分「待採購」與「現貨」兩個頁籤。待採購的公開回應省略庫存數量。現貨回應包含庫存數量，且列表與公開詳情均限制庫存必須大於零。 |
| D-03 | R-01、R-02、R-04、R-05、R-06、R-12 | 後端從登入身份、伺服器時間及商品資料決定訂單歸屬、下單時間與成交價。建立訂單前驗證上架、接單、價格與數量。訂單、明細與現貨庫存扣除在同一交易處理，成交時的單價及原扣除數量保存在明細。 |
| D-04 | R-01、R-02、R-03、R-04、R-05、R-06 | 在現有 React／Vite 應用內建立商城與後台入口。商城提供商品列表、詳情、下單及個人訂單，後台沿用商品與訂單頁補齊對應操作。客戶訂單查詢在資料庫查詢條件中套用客戶 ID，其他客戶或無歸屬訂單以查無資料回應。 |
| D-05 | R-01 至 R-07、R-12 | 以 Alembic 增量遷移。既有訂單可保留空的客戶關聯，供管理者查詢並沿用既有統計口徑。既有商品保留庫存資料並預設為草稿、停止接單，管理者確認供貨類型及分類、補上封面後可上架。另備模擬資料與展示步驟，走完兩種角色的操作，以及跨帳號存取測試。 |
| D-06 | R-08 | 管理者可按商品設定訂金。首版提案為每件商品固定金額。有訂金品項可與一般商品混單，整張訂單選擇刷卡付清，或刷卡支付適用品項的訂金並於貨到時收取剩餘款項。後端計算金額並保存價款快照與當時告知的取消條款版本。 |
| D-07 | R-09 | 一般商品結帳讓客戶選擇線上一次付清或貨到付款。後端驗證品項是否適用所選方式並保存付款方式。付款狀態與訂單進度分開，選擇貨到付款時維持未收款。收款確認與未取件的狀態由選定的物流流程決定。 |
| D-08 | R-08、R-09、R-10 | 線上付款導至綠界付款頁，後端分別建立刷卡全額或刷卡訂金的交易，貨到付款尾款另以物流代收交易追蹤。商城不接收卡號。後端驗證綠界交易編號、金額及通知，同一通知重送時只套用一次。取消與退款的結果分開記錄。 |
| D-09 | R-01、R-11 | 先接 LINE，再接 Google。兩者使用 OpenID Connect，後端使用授權碼流程並驗證 state、nonce 與 ID Token。以登入平台和已驗證的 `sub` 對應商城帳號。登入後可加綁另一種平台，帳號與既有訂單保持同一歸屬。相同電子郵件不觸發自動合併。 |
| D-10 | R-02、R-03、R-12 | 以商品上架狀態控制商城可見性，接單狀態繼續控制是否可下單。圖片檔案存放於檔案儲存空間，`product_images` 保存商品關聯、圖片 UUID 及順序。草稿可有零張圖片，已上架商品至少保留一張。 |
| D-11 | R-04、R-05、R-06 | 商城訂單另記錄四階段履約進度。付款與取消沿用各自的狀態判斷。訂單取消時依原扣除數量回補庫存，取消與回補在同一交易完成。 |

## 資料流程

### 註冊與登入（D-01、D-09）

1. 客戶在商城選擇已開通的平台。首階段提供 LINE，後續加入 Google。FastAPI 建立本次登入的 `state` 和 `nonce`，瀏覽器前往第三方授權頁。
2. 第三方將授權結果導回 FastAPI。後端驗證回呼、交換授權碼並驗證 ID Token，再以平台與外部身分識別碼查詢商城帳號。首次驗證成功時建立客戶帳號。
3. FastAPI 建立工作階段並導回商城。之後查詢訂單時，系統從工作階段取得帳號 ID，並在資料庫查詢中限制資料歸屬。

### 加綁登入身分（D-09）

1. 客戶從帳號設定啟動加綁。後端要求近期重新驗證既有登入身分，並將加綁請求與目前商城帳號及工作階段關聯。
2. 客戶授權另一平台後，後端驗證回呼及新的身分，確認它尚未綁定其他商城帳號，再寫入同一帳號的 `login_identities`。
3. 後續任一已綁定身分登入時，皆取得同一商城帳號 ID。若身分已屬於另一帳號，提示無法加綁，兩邊訂單維持原歸屬。

### Demo 管理者開通（D-01、D-09）

專案開發者先以自己的 LINE 帳號登入 Demo，建立一般商城帳號。開發者確認該帳號的商城帳號 ID 後，使用僅部署維護者可執行的指令，將該帳號的 `accounts.role` 設為管理者，並記錄操作人、目標帳號、時間及變更結果。開發者重新登入後可進入管理後台。公開註冊、加綁流程及客戶 API 均無授權角色的操作。個人 LINE 身分由登入流程建立，部署指令以商城帳號 ID 指定授權對象。

### 商品草稿、圖片與上架（D-05、D-10）

1. 管理者儲存商品草稿後，取得商品 ID，再上傳一張或多張圖片。FastAPI 驗證管理權限、檔案大小與可解碼的圖片格式，並產生儲存鍵。
2. 先儲存圖片檔，再新增圖片紀錄。若資料庫寫入失敗，清理本次上傳的檔案。圖片請求由服務檢查商品上架狀態，草稿圖片僅供管理者預覽。
3. 管理者上架時，後端確認至少有一張已成功儲存並登記的圖片，再更新上架狀態。上架與圖片移除須在同商品的交易內協調，避免同時操作留下沒有封面的已上架商品。移除成功後再清理圖片檔，失敗可重試。

### 商品瀏覽、下單與付款（D-02 至 D-04、D-06 至 D-08、D-10）

```mermaid
sequenceDiagram
    actor Customer as 客戶
    participant Shop as 商城
    participant API as FastAPI
    participant DB as 資料庫
    participant Payment as 綠界
    Customer->>Shop: 選擇商品、數量及適用付款方式
    Shop->>API: 送出結帳請求
    API->>DB: 讀取商品、上架與接單狀態及現價
    alt 商品無法接單、數量無效或價格已變更
        API-->>Shop: 顯示原因或要求確認新價格
    else 商品與結帳資料有效
        API->>DB: 同一交易保存訂單與明細並扣除現貨庫存
        alt 全單無訂金商品且選全額貨到付款
            API-->>Shop: 回傳訂單與未收款狀態
        else 全額或訂金線上付款
            API->>DB: 為待付款訂單建立付款交易
            API-->>Shop: 回傳綠界付款導向資訊
            Shop->>Payment: 導向付款頁
            Payment->>API: 傳送後端付款通知
            API->>DB: 驗證交易結果，確認成功後才成立整張訂單
            opt 選擇訂金方案且付款成功
                API->>DB: 記錄全單剩餘款項，待貨到代收
            end
            Shop->>API: 查詢已記錄的付款結果
            API-->>Shop: 回傳付款狀態
        end
    end
```

待採購頁籤省略庫存數量。現貨頁籤顯示庫存，公開查詢不回傳庫存為零的現貨。現貨扣庫存自接受訂單送出時生效。若須線上付款，待付款期間維持已扣除的數量，付款確認後才進入履約。物流確認代收後，系統才將尾款記為已收。

### 訂單履約與取消（D-03、D-11）

- 正常履約順序為「待採買」→「已採買待出貨」→「已出貨」→「訂單已完成」。提案讓純現貨訂單成立後直接從「已採買待出貨」開始，包含待採購商品的訂單從「待採買」開始。
- 待付款顯示在履約開始前。已取消獨立於四個正常階段。只有正式取消才回補，付款失敗或未取件本身不改動庫存。
- 現貨扣除使用同一資料庫交易的條件更新，只有庫存足夠才扣除。如果任一品項不足，回滾整張訂單與所有扣除。取消時，以原明細保存的扣除數量回補，並以訂單狀態轉換防止重複回補。

## 資料模型

以下結構圖以 Mermaid 呈現，`PK` 代表主鍵，`FK` 代表外鍵。圖中列出主要欄位，完整既有結構以 SQLAlchemy 模型與 Alembic 遷移為準。

### 現行資料模型

依據目前儲存庫的模型與遷移。商品、訂單與明細是商城可沿用的核心。AI 執行、補貨提案、異常與預測使用既有資料表，背景任務和週報各自保存資料。

```mermaid
erDiagram
    orders ||--o{ order_items : contains
    products ||--o{ order_items : referenced_by
    agent_runs ||--o{ tool_executions : records
    agent_runs ||--o{ stock_adjustment_proposals : produces
    products o|--o{ stock_adjustment_proposals : targets
    products o|--o{ anomaly_events : concerns
    products o|--o{ forecast_runs : forecasts

    products {
        int id PK
        string sku UK
        string name
        int price_cents
        int stock
    }
    orders {
        int id PK
        datetime ordered_at
        string status
    }
    order_items {
        int id PK
        int order_id FK
        int product_id FK
        int quantity
        int unit_price_cents
    }
    agent_runs {
        uuid id PK
        string status
    }
    tool_executions {
        int id PK
        uuid run_id FK
        string tool_name
    }
    stock_adjustment_proposals {
        uuid id PK
        uuid run_id FK
        int product_id FK "可為空"
    }
    anomaly_events {
        int id PK
        int product_id FK "可為空"
    }
    forecast_runs {
        uuid id PK
        int product_id FK "可為空"
    }
    background_jobs {
        int id PK
        string kind
        date period
        string status
    }
    weekly_reports {
        uuid id PK
        date period_start
        date period_end
        string status
    }
```

### 商城 Demo 資料庫草圖

對應 D-01、D-02、D-03、D-05 至 D-11。標有「新增」的資料表與欄位是商城遷移草圖。退款方式確認後再細化相關結構。

```mermaid
erDiagram
    accounts o|--o{ orders : places
    accounts ||--o{ login_identities : uses
    product_categories o|--o{ products : classifies
    products ||--o{ product_images : has
    orders ||--|{ order_items : contains
    products ||--o{ order_items : referenced_by
    orders ||--o{ payment_transactions : tracks
    orders ||--o| order_cancellations : may_have

    accounts["accounts（新增）"] {
        int id PK
        string role "管理者或客戶"
    }
    login_identities["login_identities（新增）"] {
        int id PK
        int account_id FK
        string provider "Google 或 LINE"
        string subject "已驗證的 sub"
    }
    product_categories["product_categories（新增）"] {
        int id PK
        string name
    }
    products {
        int id PK
        string sku UK
        string name
        int price_cents
        int stock "供後台使用"
        int category_id FK "新增，既有商品可待分類"
        string fulfillment_type "新增，接單後採買或現貨"
        string publication_status "新增，草稿或已上架"
        boolean accepts_orders "新增，控制是否接單"
        int deposit_per_unit_cents "新增，可空，每件商品的固定訂金提案"
    }
    product_images["product_images（新增）"] {
        uuid id PK
        int product_id FK
        int sort_order
        datetime created_at
    }
    orders {
        int id PK
        int customer_id FK "新增，既有訂單可為空"
        uuid checkout_key "同一客戶的結帳識別碼"
        datetime ordered_at
        string status "既有訂單狀態，沿用完成與取消語意"
        string fulfillment_status "新增，四階段履約進度，待付款及歷史訂單可為空"
        string payment_method "新增，刷卡付清、貨到付款或刷卡訂金加貨到尾款"
        string payment_status "新增，獨立記錄收款狀態"
        int total_cents "新增，下單總額快照"
        int deposit_due_cents "新增，選擇訂金方案時的應付訂金"
        string cancellation_policy_version "新增，下單時告知的條款版本"
    }
    order_items {
        int id PK
        int order_id FK
        int product_id FK
        int quantity
        int unit_price_cents "下單時的單價"
        int stock_deducted_quantity "新增，原扣除的現貨數量，代購與既有明細為零"
        int deposit_per_unit_cents "新增，下單時的商品訂金快照"
    }
    payment_transactions["payment_transactions（新增提案）"] {
        int id PK
        int order_id FK
        string merchant_trade_no UK "商城交易編號"
        string channel "綠界信用卡或物流代收"
        string purpose "全額、訂金或尾款"
        string provider_reference "金流或物流交易識別碼，可空"
        int amount_cents "應收金額"
        string status "交易狀態"
    }
    order_cancellations["order_cancellations（新增）"] {
        int id PK
        int order_id FK, UK
        string initiated_by "客戶或店家"
        string reason
        string refund_status "待判定、不退訂金、待退款或已退款"
        int retained_deposit_cents "實際保留的訂金，可空"
        datetime created_at
    }
```

- `login_identities` 以 `(provider, subject)` 作為複合唯一鍵，並以 `(account_id, provider)` 限制每個商城帳號對同一平台綁定一個身分。已驗證的 LINE 與 Google 身分可指向同一商城帳號，訂單仍以 `customer_id` 查詢。
- T-04 的 `POST /shop/orders` 使用客戶工作階段取得訂單歸屬。以 `(customer_id, checkout_key)` 辨識重送，已成功的同一組品項、數量與確認單價會回傳原訂單。沿用已使用的識別碼送出不同內容時回傳 `409`。價格變動時回傳當前單價，訂單與明細均不寫入。現階段總額依成交價快照加總。
- 待採購商品的公開 API 省略 `stock`。現貨公開 API 回傳庫存數量，並排除已售罄商品。付款狀態與履約進度分開記錄，既有銷售統計沿用訂單完成狀態。
- `product_images` 以 `(product_id, sort_order)` 限制同一商品的排序唯一，最前面的一張作為封面。服務以商品 ID 和圖片 UUID 產生儲存檔名與 API 網址。本機 Demo 使用獨立的檔案目錄，部署時可使用持久化磁碟。
- 商品訂金若有設定，提案為每件大於零且低於該商品售價，改價時一併重驗。已成立訂單沿用成交價及訂金快照。混單選擇訂金方案時，應付訂金為需訂金品項的每件訂金乘以各自數量後加總。貨到代收金額為整張訂單總額扣除已付訂金，包含無訂金品項的全額。刷卡一次付清與全額貨到付款的應付訂金為零，但含訂金品項的訂單僅提供兩種刷卡方案。
- 線上付款可先保存一筆待付款訂單供綠界交易對帳。後端確認全額或足額訂金成功後，在同一資料庫交易更新付款狀態並使整張訂單成立。未付款時，管理端可查詢待付款紀錄，所有品項均不進入採買或出貨流程。
- 一筆訂單可有多筆交易，刷卡訂金與貨到尾款分開記錄。只有已確認的成功交易計入已收金額。同一筆訂單的尾款代收紀錄只建立一次，取消後不再收取未付尾款。
- 符合已告知且適用的訂金保留條件時，取消紀錄保存保留金額，原刷卡成功交易維持原狀。其餘情況進入退款判定。正式上線前確認適用條款及法定解除權。[消費者保護法第 19 條](https://law.moj.gov.tw/LawClass/LawAll.aspx?PCode=J0170001) · [行政院消保處通訊交易案例](https://cpc.ey.gov.tw/Page/C0D78C3C8137E3E2)

## 錯誤處理策略

| 情境 | 系統處理 |
| --- | --- |
| 未登入、角色無權限、訂單不屬於呼叫者 | 未登入回應 `401`，已登入但無管理權限回應 `403`。客戶查詢不存在或不屬於自己的訂單時一律回應 `404`。 |
| 登入取消、回呼逾期或第三方驗證失敗 | 提示重新登入，保留原有帳號資料。驗證成功後才建立帳號與工作階段。 |
| 數量無效、已停止接單或結帳期間改價 | 回傳可顯示的原因。若價格變動，更新結帳資訊並要求客戶確認後再送出。驗證失敗時不建立訂單。 |
| 儲存訂單或明細失敗 | 回滾同一交易，避免留下不完整訂單。前端顯示簡短錯誤訊息，後端以請求識別碼記錄去除敏感資訊的錯誤。 |
| 圖片上傳無效、缺少封面或嘗試移除最後一張 | 說明上傳限制或封面要求。上傳失敗保留既有圖片，缺少封面時保留原上架狀態。 |
| 付款失敗、通知無效、重送或取消後才收到成功通知 | 付款失敗時保留訂單與付款結果。通知驗證失敗或交易資訊不符時保留原狀態。有效通知重送時只套用一次。若訂單已取消，仍記錄實際收款並交由退款流程判定，維持取消狀態與停止代收尾款。 |

## 測試策略

| 層級 | 驗證重點 |
| --- | --- |
| 單元測試 | 驗證數量、付款方式適用性、成交金額與訂金計算。訂金計算案例依確認後的計價規則補齊。 |
| API 與資料庫整合測試 | 用 pytest 驗證角色與訂單隔離、兩個商品頁籤的庫存欄位與零庫存過濾、成交價保留、改價重確認及交易回滾。驗證現貨競爭不超賣、取消回補一次和履約階段更新。 |
| 商品圖片與上架測試 | 驗證無圖可存草稿、草稿無法從公開列表與詳情查閱、沒有封面不能上架、有圖可上架、已上架商品無法移除最後一張圖，以及上傳失敗時清理本次新增的檔案。 |
| 第三方串接測試 | 自動化測試模擬 Google、LINE 及綠界回應。涵蓋首次與重複登入、無效回呼、付款成功與失敗、金額不符及通知重送。另用綠界測試環境驗證端到端回呼。 |
| Demo 驗收 | 使用模擬商品與管理者、兩位客戶帳號操作，驗證手機瀏覽、商品改價、下單、管理端查單和跨帳號隔離。付款與現貨案例依已確認的流程驗收。 |

## 實作前設計檢查

| 待決問題 | 為什麼要先決定 | 影響任務 |
| --- | --- | --- |
| 首版是否採每件固定訂金？哪些取消情境須退款？ | 固定金額是目前資料模型提案。取消情境決定是否能保留訂金。 | T-07、T-09 |
| 貨到付款採宅配或超商取貨？管理者何時可採買，未取件如何處理？ | 會決定管理端何時前進訂單狀態，以及如何記錄收款與退件。 | T-08 後續物流與採買流程 |
| 待付款多久取消？何時將未取件轉為取消？何時確認訂單完成？ | 取消會觸發庫存回補，完成會影響銷售統計。需先確認由誰操作或觸發。 | T-11、T-13 |
| 正式營運時如何撤銷或移交管理者角色？ | Demo 管理者由專案開發者自行開通。正式營運的角色移交另行規劃。 | 後續營運規劃 |
| 付款通知重送時如何辨識同一筆交易？ | T-04 已定義結帳識別碼；T-09 仍需依金流的交易識別資料處理付款通知重送。 | T-09 |

## 方案取捨

- 維持單一前端專案與 API，讓 Demo 能共用現有後台、型別驗證和測試。商城及管理端各自提供導覽，權限由 API 執行。
- 供貨類型以管理者設定為準。既有訂單入口保留原行為，商城現貨下單採交易內扣除。回補以訂單明細的原扣除數量為準，可處理商品供貨類型在下單之後被管理者修改的情況。
- 現有訂單服務接受呼叫方傳入狀態與時間。商城下單應使用獨立的請求 schema 與端點，服務層可共用符合兩種入口規則的持久化邏輯。

規劃基準見 [資料模型](../backend/app/models.py)、[訂單服務](../backend/app/services/orders.py) 與 [前端入口](../frontend/src/main.jsx)。

第三方登入規格見 [Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect) 與 [LINE 網頁登入](https://developers.line.biz/en/docs/line-login/web/integrate-line-login/)。
