# TeamOps Communicator

A real-time team communication, task/checklist management, and operational productivity analytics platform built with **Flask**, **Flask-SocketIO**, **SQLAlchemy**, and **Chart.js**.

Designed as an end-to-end full-stack & analytics portfolio project combining **real-time WebSocket collaboration**, **Role-Based Access Control (RBAC)**, **SQL-backed team KPI analytics**, **multi-sheet Excel (`.xlsx`) & CSV exports**, **REST API v1**, **Docker**, and **automated CI tests**.

---

## Key Features

### Real-Time Collaboration & Task Operations
- **Live WebSocket Messaging (`Flask-SocketIO`)**: Instant channel messaging, live message editing, and live deletion broadcast across connected clients.
- **Role-Based Access Control (RBAC)**:
  - **Admins** manage users (`/admin`), promote/demote roles, create tasks/channels, manage channel membership, and moderate content.
  - **Members** access only channels and tasks they are assigned to (strict server-side channel & report isolation preventing IDOR).
- **Tasks & Checklists**: Each task provisions a dedicated channel with interactive checklist items, completion attribution (`completed_by`, `completed_at`), and a dedicated task detail view (`/task/<id>`).

### Team Productivity & BI Analytics (`/analytics`)
- **KPI Overview**: Checklist completion rate (%), total team messages, pending vs. completed tasks, active team members, and **average checklist turnaround time (hours)**.
- **Interactive Visualizations (Chart.js)**:
  - Daily activity trend (messages vs. completed checklist items over 7 / 14 / 30 / 90 days)
  - Team productivity leaderboard
  - Channel completion progress (stacked completed vs. pending)
  - 24-hour collaboration heatmap (peak team activity hours)
- **Business Exports**:
  - **CSV** (`/analytics/export/csv`) — UTF-8 BOM encoded for direct import into Polish/EU Excel.
  - **Styled Multi-Sheet Excel** (`/analytics/export/xlsx`) — 4 worksheets (`Summary KPIs`, `User Productivity`, `Channel Progress`, `Completed Items Log`) built with `openpyxl`.
- **Individual Annual Reports** (`/user_report/<user_id>`): Per-user task history and activity metrics.

### Security & Engineering Highlights
- Environment-based configuration via `.env` (`.env.example` included; no hardcoded secrets).
- Global CSRF protection (`Flask-WTF`), HTTP-only `SameSite=Lax` session cookies, and security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).
- Server-side identity binding on every Socket.IO event (`current_user` strictly enforced — prevents username spoofing and unauthorized room joins).
- Strict HTML escaping on dynamic frontend updates (prevents DOM XSS).
- Automated `pytest` test suite covering authentication, RBAC, IDOR isolation, Socket.IO security, analytics math, exports, and REST API endpoints, wired into **GitHub Actions CI**.

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Backend** | Python 3.12+, Flask 3.1, Flask-SocketIO, Flask-Login, Flask-WTF |
| **Database & ORM** | SQLAlchemy 2.0, SQLite (dev) / PostgreSQL-ready (`DATABASE_URL`), Flask-Migrate |
| **Analytics & Exports** | SQL aggregations (`GROUP BY` / `COUNT`), `openpyxl` (`.xlsx`), CSV, Chart.js 4 |
| **Frontend** | Jinja2, Ops Deck Dark UI (custom CSS Grid/Flexbox), Socket.IO client |
| **DevOps & QA** | pytest, GitHub Actions CI, Docker, Gunicorn |

---

## Quick Start (Local)

```bash
# 1. Clone and enter the project
git clone https://github.com/Krystian137/TeamOps-Communicator.git
cd TeamOps-Communicator

# 2. Create virtual environment & install dependencies
python -m venv .venv
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate
pip install -r requirements.txt

# 3. Configure environment (optional for local dev)
copy .env.example .env

# 4. Seed realistic demo data (recommended for instant dashboard & chat preview)
python seed_demo.py

# 5. Start the app
python main.py
```

Open `http://127.0.0.1:5001` in your browser.

### Demo Accounts (after `python seed_demo.py`)
- **Admin:** `admin@teamops.dev` / `Admin123!`
- **Member:** `anna@teamops.dev` / `Member123!`

*(Tip: Without running `seed_demo.py`, the very first account registered via `/register` automatically receives Administrator privileges. You can also manage users locally via `python admin_tools.py`.)*

---

## Running with Docker

```bash
docker build -t teamops-communicator .
docker run -p 5001:5001 -e SECRET_KEY="change-me" teamops-communicator
```

---

## REST API v1 Endpoints

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `GET` | `/api/v1/health` | Public | Healthcheck & version status |
| `GET` | `/api/v1/analytics/overview?days=30` | Login | Team KPIs, leaderboard, channel progress, daily/hourly series |
| `GET` | `/api/v1/reports/monthly/<year>/<month>` | Login | Structured monthly checklist completion report |
| `GET` | `/analytics/export/csv` | Login | Download UTF-8 BOM CSV productivity summary |
| `GET` | `/analytics/export/xlsx` | Login | Download 4-sheet styled Excel workbook |

---

## Running Tests

```bash
pytest -v
```

Tests verify:
- Registration, duplicate email/username handling, login, and security headers
- RBAC enforcement on admin & task management endpoints
- Channel & report IDOR isolation
- Task creation (duplicate title handling), checklist toggle, task detail comments, and cascading channel deletes
- Socket.IO server-side identity enforcement (anti-spoofing) & private room protection
- Team analytics math, CSV/Excel export integrity, and REST API v1 responses

---

## Project Structure

```text
TeamOps-Communicator/
├── .github/workflows/ci.yml   # GitHub Actions CI running pytest
├── templates/                 # Ops Deck UI templates (chat, analytics, admin, reports)
├── static/css/style.css       # Custom dark Ops Deck stylesheet
├── tests/                     # Automated pytest suite
├── analytics.py               # SQL aggregations, KPI calculations, CSV & Excel exports
├── routes.py                  # HTTP routes, RBAC helpers, Socket.IO handlers, REST API v1
├── models.py                  # SQLAlchemy 2.0 relational models with cascading deletes
├── forms.py                   # Flask-WTF validated forms
├── config.py                  # Environment-driven configuration & TestingConfig
├── extensions.py              # Flask extensions initialization
├── main.py                    # Application factory & local Socket.IO entrypoint
├── wsgi.py                    # Production Gunicorn WSGI entrypoint
├── seed_demo.py               # One-command demo workspace seeder
├── admin_tools.py             # Local CLI user/admin management tool
├── Dockerfile                 # Containerized production setup
└── requirements.txt           # Pinned Python dependencies
```

---

## Author

**Krystian Puch** — Computer Science Engineer & Data / Business Analyst  
[GitHub](https://github.com/Krystian137) · [LinkedIn](https://www.linkedin.com/in/krystian-puch137/)
