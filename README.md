# Smart AI-Powered Online Quiz Application

A secure, modern, AI-powered online quiz platform built for approximately **200 concurrent students**.

- **Frontend:** HTML5, CSS3, Vanilla JavaScript (responsive desktop/tablet/mobile).
- **Backend:** Python FastAPI, REST API, SQLAlchemy ORM, JWT auth, `bcrypt` password hashing.
- **Database:** **Aiven Cloud MySQL 8.0** (with connection pooling, SSL, indexes, and transactions). SQLite is supported strictly for local development without cloud credentials.
- **AI Integration:** Google Gemini API or any OpenAI-compatible LLM API (keys stored strictly in backend environment variables).

---

## Key Features

- **Separate Admin & Student Login Portals** — NO student self-registration or sign-up. Only admin-created Student IDs and passwords can access the Student Portal.
- **Admin-Only Student Management** — Generate IDs & strong passwords, create/edit/toggle/reset/delete students, search & filter, CSV/Excel import & Excel export.
- **AI Question Generator** — Syllabus-driven MCQ generation with automatic difficulty distribution (e.g., 10 → 4 Easy, 3 Medium, 3 Hard) or custom distribution, duplicate prevention, preview/edit/regenerate/delete, and **mandatory Admin approval** before saving to the Question Bank.
- **Question Bank & Quiz Management** — Manual CRUD, CSV/Excel import/export, quiz scheduling, negative marking, publish/activate controls, optional review toggle.
- **Randomized Sequences & Option Shuffling** — Persisted per attempt in the database so page refreshes never reshuffle questions. Honestly warns when the pool is too small to guarantee unique subsets across 200 students.
- **Individual Server-Side Timer** — Starts only when each student clicks **Start Quiz**, survives refreshes, cannot be reset or extended, auto-saves answers, and auto-submits on expiry.
- **Automatic Evaluation, Analytics, PDF & Excel Reports** — Instant scoring, admin charts, live quiz monitoring, downloadable student review PDFs, and admin Excel/PDF exports.
- **Security Hardening** — `bcrypt` password hashing, JWT role-based access control, login rate limiting (Redis optional + in-memory fallback), student ownership isolation, ORM parameterized queries, security headers.

---

## Project Folder Structure

```text
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app, security headers, CORS, static hosting
│   │   ├── config.py            # Environment config (pydantic-settings)
│   │   ├── database.py          # SQLAlchemy engine, Aiven MySQL pooling & SSL
│   │   ├── models/              # All 13 core tables + ai_question_drafts & app_settings
│   │   ├── schemas/             # Pydantic v2 validation schemas
│   │   ├── auth/                # bcrypt, JWT, RBAC dependencies, login rate limiter
│   │   ├── ai/                  # Gemini & OpenAI-compatible question generator
│   │   ├── services/            # Quiz randomization, concurrency-safe evaluation, logs, cache
│   │   ├── routes/              # REST API routers
│   │   └── utils/               # PDF (ReportLab), Excel/CSV (openpyxl), ID/PW generator
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── index.html               # Portal selector (Admin / Student)
│   ├── admin-login.html
│   ├── student-login.html       # NO self-registration
│   ├── admin-dashboard.html     # All 10 sidebar sections
│   ├── student-dashboard.html
│   ├── quiz.html                # Distraction-free live quiz interface
│   ├── results.html             # Summary, optional answer review & PDF download
│   ├── css/styles.css
│   ├── js/
│   └── assets/logo.svg
├── database/
│   ├── schema_mysql.sql         # Aiven Cloud MySQL 8.0 DDL
│   └── seed_data.py             # Sample admin, students, 15 questions & published quiz
├── load_tests/
│   ├── locustfile.py            # Locust load test (200 virtual users)
│   └── k6_load_test.js          # k6 load test script
├── tests/
│   └── test_app.py              # Automated pytest verification suite
└── docs/
    ├── API.md
    └── DEPLOYMENT.md
```

---

## Quick Start (Local Development)

### 1. Create virtual environment & install dependencies

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r backend\requirements.txt
```

### 2. Configure environment variables

Copy `backend/.env.example` to `backend/.env` and update:
- `JWT_SECRET_KEY` (generate via `python -c "import secrets; print(secrets.token_urlsafe(48))"`)
- `DEFAULT_ADMIN_USERNAME` and `DEFAULT_ADMIN_PASSWORD`
- For **Aiven Cloud MySQL**, set `DATABASE_URL`, `DB_SSL_REQUIRED=true`, and `DB_SSL_CA=path/to/ca.pem`
- For **live AI question generation**, set `GEMINI_API_KEY` or `OPENAI_API_KEY`

> Note: Without an AI API key, `AI_ALLOW_DEMO_FALLBACK=true` lets you test the full generator → edit → regenerate → approve workflow offline using clearly labeled `[DEMO]` template questions. Set `AI_ALLOW_DEMO_FALLBACK=false` in production.

### 3. Seed sample data

```powershell
.venv\Scripts\python.exe database\seed_data.py
```

Default seeded credentials (change immediately in production!):
- **Admin:** `admin` / `ChangeMe@Admin123`
- **Sample Students:** `STU-CSE-2026-0001` .. `0003` / `Student@123`

### 4. Run the server

```powershell
cd backend
..\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --reload
```

Open:
- **Portal Home:** `http://127.0.0.1:8000/`
- **Swagger API Docs:** `http://127.0.0.1:8000/docs`

---

## Running Automated Tests

```powershell
.venv\Scripts\pytest.exe tests\test_app.py -v
```

## Load Testing (~200 Concurrent Students)

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for instructions on preparing 200 test student accounts and running Locust or k6 against Aiven Cloud MySQL.
