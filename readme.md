# Daigou-desk

Daigou-desk 是為單一 LINE 代購店家開發的商城與營運後台，目前處於 Demo 階段。

現行做法是客戶先加入店家的 LINE 官方帳號，每次購買前私訊並填寫表單。店家要在聊天室與表單之間核對商品、數量與訂單進度，客戶也需要再詢問出貨情況。

這個專案把接單與查單集中到商城。店家可以透過 LINE 分享商品連結，客戶在網站瀏覽、下單並查詢訂單。店家從賣家入口管理商品和查看訂單。

## 開發框架與工具

| 用途 | 技術 |
| --- | --- |
| 前端 | React、Vite、npm |
| 後端 | Python 3.12、FastAPI、Pydantic、Uvicorn |
| 資料庫與遷移 | SQLAlchemy、SQLite、PostgreSQL、Alembic |
| 依賴管理與測試 | Poetry、pytest、HTTPX |
| 規劃中的外部串接 | LINE Login、Google 登入、綠界金流 |

## 專案規劃

[需求框架](docs/requirement.md) · [MVP 資料庫與關聯圖](docs/database.md) · [前端設計指南](docs/frontend-design.md)

## 本機後台登入

管理 API 需要管理者工作階段。本機可使用測試登入碼。

先在專案根目錄執行。以下 PowerShell 環境變數只套用至目前視窗，並假設已依 `pyproject.toml` 安裝 Poetry 依賴。

```powershell
poetry run python -m backend.scripts.init_db
$env:DEV_LOGIN_ENABLED = 'true'
$env:SESSION_COOKIE_SECURE = 'false'
poetry run python -m backend.scripts.manage_accounts create-dev-account
```

使用上一個指令輸出的帳號 ID。下例的帳號 ID 為 `1`。

```powershell
poetry run python -m backend.scripts.manage_accounts grant-admin 1
poetry run python -m backend.scripts.manage_accounts issue-dev-code 1
poetry run uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

另開視窗進入 `frontend/`。安裝前端依賴後，執行 `npm run dev -- --host 127.0.0.1`，開啟 `http://127.0.0.1:5173/seller` 並貼上登入碼。登入碼有效五分鐘，只能使用一次。登入後的工作階段有效八小時，登出會立即撤銷工作階段。若需要補發登入碼，可在另一個 PowerShell 視窗設定 `DEV_LOGIN_ENABLED=true`，指定相同資料庫，再執行 `issue-dev-code`。

客戶透過商城的登入頁註冊並以電子郵件和密碼登入，註冊時填寫姓名、身分證字號及出生年月日。客戶呼叫管理 API 時會收到 `403`。受保護的寫入 API 需要工作階段 Cookie 和 `X-CSRF-Token` 標頭，前端會自動帶入。API 測試工具可從登入回應或 `GET /auth/session` 取得 CSRF 憑證。

部署環境保留 `DEV_LOGIN_ENABLED=false`、`SESSION_COOKIE_SECURE=true`，並透過 HTTPS 使用後台。只有具備部署 Shell 與對應資料庫存取權的維護者可執行 `grant-admin`。每次授權指令會在 `admin_grant_audit` 記錄 Shell 操作者、帳號 ID、時間與結果。授權後須重新登入。

## 後台商品管理

先執行 `poetry run python -m backend.scripts.init_db`，將資料庫升級至目前版本。

登入後進入「商品管理」。商品以封面卡片顯示，可切換「已上架」、「未上架」、「草稿」或「全部商品」，並依商品名稱、售價區間、供貨類型及接單狀態篩選。下架後移到「未上架」，新增商品先儲存為草稿。

點商品卡片開啟編輯頁，可修改商品名稱、售價、分類、供貨類型及接單狀態。新商品預設為代購且停止接單。「現貨」可編輯庫存，切換供貨類型會保留庫存，既有訂單維持原成交單價。

在編輯頁的「預覽圖與上架」上傳 JPEG、PNG 或 WebP 靜態圖片。每張上限 5 MiB、1,600 萬像素，每件商品最多 10 張。圖片驗證後轉存為 WebP。第一張圖片為封面，可從其他圖片按「設為封面」更換。至少有一張有效圖片才可上架，已上架商品可先下架或補上替代圖片再移除最後一張圖。

上架狀態控制商城商品和圖片的可見範圍，接單狀態控制是否接受下單。圖片預設存在專案根目錄的 `product-images/`，部署時可用 `PRODUCT_IMAGE_DIR` 指向可寫入的持久化磁碟。備份需同時保留資料庫和該目錄。

## 客戶商城瀏覽

啟動前後端後，開啟 `http://127.0.0.1:5173`。商城可直接瀏覽，並可依代購、現貨與分類篩選。商品列表顯示封面、名稱、價格與供貨類型，詳情連結可直接分享，並依順序顯示商品圖片。

待採購商品可在庫存為零時顯示，公開頁面省略庫存欄位。現貨商品會顯示庫存。草稿、已下架及零庫存現貨在列表、公開詳情與公開圖片網址均無法瀏覽。

公開 API 為 `GET /shop/products`、`GET /shop/products/{product_id}` 與 `GET /shop/categories`，前端透過同源 `/api` 存取。商品列表支援 `fulfillment_type`、`category_id` 與分頁條件。

## 代購下單 API

`POST /shop/orders` 需要已完成註冊的客戶工作階段 Cookie、`X-CSRF-Token` 及 UUID v4 格式的 `Idempotency-Key`。從登入回應取得 CSRF 憑證。先在後台上架一件待採購商品並開放接單，再以該商品 ID 與目前單價送出：

```json
{"items": [{"product_id": 1, "quantity": 2, "expected_unit_price": "12.95"}]}
```

成功回傳 `201`、訂單編號、總額及初始狀態 `pending`。若收到 `409` 且 `detail.code` 為 `price_changed`，以 `detail.items` 顯示新單價，等客戶確認後再送出。成功後若同一客戶以原 key 重送原內容，回傳 `200` 與同一筆訂單；已使用的 key 若搭配不同內容則回傳 `409`。收到 `503` 或連線中斷時，沿用原 key 及內容重試。MVP 的購物車與下單支援開放接單的代購商品。

## 商城下單與雙端查單

訪客可直接瀏覽商品。客戶登入後，可在代購商品頁選擇數量並加入購物車，從導覽的購物車圖示進入 `/shop/cart`，調整品項後一次下單。同一分頁會依帳號保存購物車。商品改價時，頁面會更新單價與總額，待客戶再次確認。若暫時無法確認結果，可在同一分頁按「重試送出」，或開啟「我的訂單」核對。

商城的「我的訂單」顯示目前客戶的訂單編號、時間、狀態和總額，詳情會顯示品項、數量及原成交單價。對應 API 為 `GET /shop/orders` 和 `GET /shop/orders/{order_id}`，查詢他人或無客戶關聯的訂單會回傳 `404`。

客戶可從商城頁首選「商品」回到商品列表。管理者從 `/seller` 登入後台。若客戶誤開後台網址，系統確認身分後會導回商城首頁。

管理者可在後台的「訂單管理」查看所有訂單。點選已註冊客戶的姓名，可查看姓名、身分證字號及出生年月日。尚無基本資料的客戶會顯示帳號編號，未關聯客戶的舊訂單會顯示「無客戶關聯」。

管理者可把待處理訂單標記為已採購，再標記為已出貨。商城的「我的訂單」顯示相同狀態。「訂單已完成」預留給物流取貨完成回報，物流商尚待選定。
