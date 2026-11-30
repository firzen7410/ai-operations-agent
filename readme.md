# AI Operations Agent

AI Operations Agent 是為單一 LINE 代購店家開發的商城與營運後台，目前處於 Demo 階段。

現行做法是客戶先加入店家的 LINE 官方帳號，每次購買前私訊並填寫表單。店家要在聊天室與表單之間核對商品、數量與訂單進度，客戶也需要再詢問出貨情況。

這個專案希望把接單與查單集中到商城。店家可以透過 LINE 分享商品連結，客戶在網站瀏覽、下單並查詢進度。店家則在同一個後台管理商品、整理訂單並追蹤採買與出貨。現有的 AI 營運功能可協助查詢銷售與庫存資料。

## 開發框架與工具

| 用途 | 技術 |
| --- | --- |
| 前端 | React、Vite、npm |
| 後端 | Python 3.12、FastAPI、Pydantic、Uvicorn |
| 資料庫與遷移 | SQLAlchemy、SQLite、PostgreSQL、Alembic |
| 依賴管理與測試 | Poetry、pytest、HTTPX |
| AI 營運助理 | Groq API |
| 規劃中的外部串接 | LINE Login、Google 登入、綠界金流 |

## 專案規劃

[使用者故事與驗收標準](docs/requirement.md) · [系統設計](docs/design.md) · [開發任務](docs/task.md)
