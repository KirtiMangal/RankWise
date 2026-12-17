# Deploying RankWise

RankWise can be deployed either as a **single full-stack service** (recommended, using the root `Dockerfile`) or as **split Frontend (Vercel) + Backend (Render/Railway)**.

---

## Option 1: Single-Click Full-Stack Deployment on Render (Recommended)

This deploys the React frontend, FastAPI backend, and PostgreSQL database together using `Dockerfile` and `render.yaml`.

### 1. Push the project to GitHub
Initialize a Git repository **inside** `c:\Users\HP\Desktop\Kirti1` (do not use your home directory):

```powershell
cd c:\Users\HP\Desktop\Kirti1
git init
git add .
git commit -m "Initial RankWise MVP"
git branch -M main
git remote add origin https://github.com/<your-username>/rankwise.git
git push -u origin main
```

### 2. Deploy via Render Blueprint
1. Sign in to [Render](https://render.com).
2. Click **New + → Blueprint** and connect your `rankwise` GitHub repository.
3. Render automatically reads `render.yaml`, provisions `rankwise-db` (PostgreSQL) and `rankwise` (Docker Web Service), generates a secure `JWT_SECRET`, and verifies `/healthz`.
4. Once live, open `https://<your-service>.onrender.com` (and `/docs` for Swagger API docs).
   - Optional: set `AI_ENABLED=true` in Render **Environment** to enable advisory AI resume parsing & match summaries.

> **Note on Render Free Tier:** Ephemeral container filesystems reset on redeploy for uploaded resume/export files unless you attach a persistent disk mounted at `/app/backend/storage` (or swap `LocalPrivateStorage` for S3/R2).

---

## Option 2: Split Deployment (Frontend on Vercel + Backend on Render)

### Backend on Render
1. Create a **Web Service** on Render with Root Directory `backend`.
2. Build Command: `pip install -r requirements.txt`
3. Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
4. Environment Variables:
   - `DATABASE_URL`: your PostgreSQL connection string (Neon / Supabase / Render Postgres)
   - `JWT_SECRET`: random 32+ character secret
   - `CORS_ORIGINS`: `https://<your-vercel-app>.vercel.app`
   - `AI_ENABLED`: `false` (or `true`)

### Frontend on Vercel
1. Import the repo in [Vercel](https://vercel.com) with Root Directory `frontend`.
2. Framework Preset: **Vite** (`npm run build`, output `dist`).
3. Environment Variable:
   - `VITE_API_BASE_URL`: `https://<your-render-backend>.onrender.com/api/v1`
4. `frontend/vercel.json` is already configured for SPA routing.

---

## Option 3: Local / Self-Hosted Docker

```powershell
cd c:\Users\HP\Desktop\Kirti1
docker build -t rankwise:latest .
docker run -d -p 8000:8000 -e JWT_SECRET="replace-with-32-char-secret-key!!" --name rankwise rankwise:latest
```

Then open `http://localhost:8000`.
