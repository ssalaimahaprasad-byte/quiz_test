# REST API Documentation

Interactive OpenAPI documentation is automatically served at `/docs` (Swagger UI) and `/redoc`.

## Authentication (`/api/auth`)
- `POST /api/auth/admin/login` — Authenticate admin (`username`, `password`). Rate-limited.
- `POST /api/auth/student/login` — Authenticate student (`student_id`, `password`). Rate-limited.
- `GET /api/auth/admin/me` — Current admin profile (Bearer token, `admin` role).
- `GET /api/auth/student/me` — Current student profile (Bearer token, `student` role).
- `POST /api/auth/logout` — Logout acknowledgement.
- **Note:** There is intentionally NO student self-registration endpoint.

## Admin Dashboard & Monitoring (`/api/admin`)
- `GET /api/admin/dashboard` — KPI summary, difficulty distribution, recent results, recent activity logs.
- `GET /api/admin/monitoring/live?quiz_id=` — Live in-progress and recent 24h quiz attempts.

## Student Management (`/api/admin/students`) — Admin Only
- `GET /api/admin/students?search=&department=&year=&section=&is_active=&page=&page_size=`
- `GET /api/admin/students/generate-credentials?department=&year=`
- `POST /api/admin/students` — Create account (returns initial plain password once).
- `PUT /api/admin/students/{id}` — Update student details.
- `POST /api/admin/students/{id}/reset-password` — Reset password (returns new password once).
- `PATCH /api/admin/students/{id}/toggle-active` — Activate/deactivate student.
- `DELETE /api/admin/students/{id}` — Delete student.
- `POST /api/admin/students/import` — Bulk import CSV or XLSX.
- `GET /api/admin/students/export` — Export Excel (`.xlsx`).

## Subjects, Topics & Question Bank (`/api/admin`)
- `GET /api/admin/subjects` | `POST /api/admin/subjects` | `POST /api/admin/topics`
- `GET /api/admin/questions` — Filter by `search`, `subject_id`, `topic_id`, `unit_name`, `difficulty`, `source`.
- `POST /api/admin/questions` | `PUT /api/admin/questions/{id}` | `DELETE /api/admin/questions/{id}`
- `POST /api/admin/questions/import` — Bulk import CSV or XLSX.
- `GET /api/admin/questions/export` — Export Excel (`.xlsx`).

## AI Question Generator (`/api/admin/ai`)
- `GET /api/admin/ai/status` — Active AI provider mode (never exposes API keys).
- `POST /api/admin/ai/generate` — Generate staged draft questions with exact Easy/Medium/Hard distribution.
- `GET /api/admin/ai/drafts?status=pending&batch_id=`
- `PUT /api/admin/ai/drafts/{draft_id}` — Edit draft question before approval.
- `POST /api/admin/ai/drafts/{draft_id}/regenerate` — Regenerate one draft question.
- `DELETE /api/admin/ai/drafts/{draft_id}` — Delete unwanted draft.
- `POST /api/admin/ai/approve` — Promote selected approved drafts into the Question Bank.

## Quiz Management (`/api/admin/quizzes`)
- `GET /api/admin/quizzes` | `GET /api/admin/quizzes/{quiz_id}`
- `POST /api/admin/quizzes` | `PUT /api/admin/quizzes/{quiz_id}` | `DELETE /api/admin/quizzes/{quiz_id}`
- `PATCH /api/admin/quizzes/{quiz_id}/toggle-publish`
- `PATCH /api/admin/quizzes/{quiz_id}/toggle-active`

## Student Portal & Live Quiz Engine (`/api/student`)
- `GET /api/student/dashboard` — Available, upcoming, completed quizzes & result history.
- `POST /api/student/quizzes/{quiz_id}/start` — Starts a new randomized attempt with server-side timer, or resumes an active attempt without reshuffling.
- `GET /api/student/attempts/{attempt_id}` — Fetch attempt state & server `remaining_seconds` (auto-submits if expired).
- `POST /api/student/attempts/{attempt_id}/answer` — Auto-save single answer.
- `POST /api/student/attempts/{attempt_id}/answers/bulk` — Sync queued offline answers.
- `POST /api/student/attempts/{attempt_id}/submit` — Idempotent evaluation and submission.

## Results & Reports (`/api`)
- `GET /api/student/results/{result_id}` — Strictly scoped to owning student; includes review only if `allow_review` is enabled.
- `GET /api/student/results/{result_id}/pdf` — Download student result PDF.
- `GET /api/admin/results` — Filtered results, KPIs, and chart data.
- `GET /api/admin/results/{result_id}` | `GET /api/admin/results/{result_id}/pdf`
- `GET /api/admin/reports/results/excel` | `GET /api/admin/reports/results/pdf`

## Settings & Health
- `GET /api/admin/settings` | `PUT /api/admin/settings`
- `GET /api/health`
