# RankWise — University Placement Management System

RankWise unifies student academic & portfolio profiles, job opportunities, deterministic explainable eligibility checks, applications with immutable snapshots, configurable recruitment stage tracking, in-app notifications, placement reporting, and optional advisory AI assistance.

See [docs/architecture/001-stack-and-architecture.md](docs/architecture/001-stack-and-architecture.md) for stack and design decisions.

## Project Structure

- `backend/` — FastAPI + SQLAlchemy 2.0 + Pydantic v2 + Alembic REST API (`/api/v1`)
- `frontend/` — React + TypeScript + Vite + Tailwind CSS v4 web client
- `docs/` — Architecture Decision Records (ADRs)

## Running Locally

### 1. Backend

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

To demo the optional advisory AI resume parser and match summary, set `$env:AI_ENABLED="true"` before starting `uvicorn`.

- Health check: `GET http://127.0.0.1:8000/healthz`
- OpenAPI docs: `http://127.0.0.1:8000/docs`
- On startup, `seed_demo_data()` seeds **Northbridge Institute of Technology** with demo accounts (password `RankWise#2026`):
  - Student: `aarav@northbridge.edu` (eligible), `diya@northbridge.edu` (ineligible), `kabir@northbridge.edu` (missing CGPA → `needs_review`)
  - Placement Officer: `placement@northbridge.edu`
  - Recruiters: `recruiter@northstar.io` (Northstar Labs), `talent@meridian.dev` (Meridian Cloud)
  - University Admin: `admin@northbridge.edu`

### 2. Frontend

```powershell
cd frontend
npm run dev
```

### 3. Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

```powershell
cd frontend
npx tsc -b
```
