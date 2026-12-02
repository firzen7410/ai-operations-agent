# MVP 資料庫

資料表與關聯如下。

```mermaid
erDiagram
    accounts |o--o{ orders : customer_id
    accounts ||--o{ account_sessions : account_id
    accounts ||--o{ dev_login_codes : account_id
    accounts ||--o| customer_profiles : account_id
    product_categories |o--o{ products : category_id
    products ||--o{ product_images : product_id
    products ||--o{ order_items : product_id
    orders ||--o{ order_items : order_id
    orders {
        int id PK
        int customer_id FK
        string status
    }
    products {
        int id PK
        int category_id FK
        string publication_status
        boolean has_been_published
    }
    customer_profiles {
        int account_id PK,FK
        string email UK
        string password_hash
        string name
        string national_id
        date birth_date
    }
    admin_grant_audit
    alembic_version
```

- `admin_grant_audit` 記錄管理者授權操作及結果。即使目標帳號不存在，也會記錄輸入的帳號 ID。
- `alembic_version` 記錄目前遷移版本。
- `0014_order_fulfillment` 擴充 `orders.status`，增加 `procured`（已採購）和 `shipped`（已出貨）。
- `0015_customer_registration` 新增 `customer_profiles`。密碼以加鹽的 scrypt 雜湊儲存。管理者的訂單列表可讀取客戶姓名，點開指定訂單的客戶資料才會讀取身分證字號與出生年月日。
- `0016_product_listing` 新增 `products.has_been_published` 以區分草稿和下架後的未上架商品。遷移會補上目前已上架商品的發佈紀錄。
- `0013_remove_operations` 刪除 `agent_runs`、`tool_executions`、`stock_adjustment_proposals`、`background_jobs`、`anomaly_events`、`forecast_runs` 與 `weekly_reports`，包含其歷史紀錄。執行降版只會重建空表。
