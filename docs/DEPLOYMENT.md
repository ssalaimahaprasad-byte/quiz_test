# Deployment Guide (Aiven Cloud MySQL + FastAPI + HTTPS)

## 1. Set up Aiven Cloud MySQL 8.0

1. Create a MySQL service in [Aiven Console](https://console.aiven.io/).
2. Download the service **CA Certificate** (`ca.pem`) and store it securely on your backend host (e.g., `/etc/ssl/aiven/ca.pem`).
3. Copy the connection URI from Aiven Overview and convert the scheme to `mysql+pymysql://`:
   ```env
   DATABASE_URL=mysql+pymysql://avnadmin:YOUR_PASSWORD@YOUR_HOST.aivencloud.com:PORT/defaultdb?charset=utf8mb4
   DB_SSL_REQUIRED=true
   DB_SSL_CA=/etc/ssl/aiven/ca.pem
   DB_POOL_SIZE=25
   DB_MAX_OVERFLOW=35
   DB_POOL_TIMEOUT=30
   DB_POOL_RECYCLE=1800
   ```
4. Apply the schema (`database/schema_mysql.sql`) to your Aiven MySQL database:
   ```bash
   mysql --ssl-ca=/etc/ssl/aiven/ca.pem -h YOUR_HOST.aivencloud.com -P PORT -u avnadmin -p defaultdb < database/schema_mysql.sql
   ```
   *(Alternatively, `init_db()` on FastAPI startup creates missing tables automatically.)*
5. Check your Aiven plan's `max_connections` limit! Ensure `(num_uvicorn_workers × (DB_POOL_SIZE + DB_MAX_OVERFLOW)) < max_connections` to avoid connection exhaustion.

## 2. Optional Redis (Recommended for Multi-Worker Production)

When running multiple Gunicorn/Uvicorn workers, enable Redis so login rate limiting is shared across all workers:
```env
REDIS_ENABLED=true
REDIS_URL=redis://YOUR_REDIS_HOST:6379/0
```

## 3. Configure AI Provider (Backend Only)

- **Gemini:**
  ```env
  AI_PROVIDER=gemini
  GEMINI_API_KEY=your_gemini_key
  GEMINI_MODEL=gemini-2.0-flash
  AI_ALLOW_DEMO_FALLBACK=false
  ```
- **OpenAI / OpenAI-Compatible:**
  ```env
  AI_PROVIDER=openai
  OPENAI_API_KEY=your_api_key
  LLM_BASE_URL=https://api.openai.com/v1
  LLM_MODEL=gpt-4o-mini
  AI_ALLOW_DEMO_FALLBACK=false
  ```

## 4. Production Server Launch

```bash
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4 --proxy-headers
```

Place behind **Nginx / Caddy / Cloud Load Balancer** terminating **HTTPS (TLS 1.2+)** and forwarding `X-Forwarded-For` and `X-Forwarded-Proto`.

## 5. Load Testing (~200 Concurrent Students)

Before claiming production readiness for 200 concurrent students, test against your actual Aiven Cloud MySQL instance:

1. Bulk-create 200 test accounts (`LOAD-2026-0001` .. `LOAD-2026-0200`) with password `LoadTest@123` via Admin CSV import or a temporary script.
2. Run **Locust**:
   ```bash
   locust -f load_tests/locustfile.py --host=https://your-domain.example.com --users 200 --spawn-rate 20 --run-time 2m --headless
   ```
3. Or run **k6**:
   ```bash
   k6 run -e BASE_URL=https://your-domain.example.com load_tests/k6_load_test.js
   ```
4. Inspect p95 latency, error rate (target `< 1%`), MySQL CPU/connections, and application memory. Clean up test student accounts afterward.
