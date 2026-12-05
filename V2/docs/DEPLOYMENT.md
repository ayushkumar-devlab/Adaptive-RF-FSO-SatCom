# TARVYOM V2 — Independent Deployment Plan

TARVYOM (V2) is designed to deploy completely independently of V1 (`https://adaptive-satcom.vercel.app/`).

---

## 1. Frontend Deployment (Separate Vercel Project)

1. Create a **new** Vercel project linked to the same GitHub repository (`ayushkumar-devlab/Adaptive-RF-FSO-SatCom`), or a dedicated V2 branch/repo.
2. Set **Root Directory** to `V2/frontend`.
3. Framework Preset: **Vite**.
   - Build Command: `npm run build`
   - Output Directory: `dist`
4. Configure Environment Variables in the V2 Vercel project:
   - `VITE_API_BASE_URL`: URL of the deployed V2 FastAPI backend (e.g., a future `tarvyom-api` service URL).
5. Assign a separate domain/URL (e.g., a future `tarvyom-satcom` Vercel project URL).
6. **Do not** alter the existing V1 Vercel project or its root directory settings.

---

## 2. Backend Deployment (Independent Python Service)

1. Deploy `V2/backend` as its own service (e.g., Render, Railway, Fly.io, or Cloud Run) with Root Directory `V2/backend`.
2. Start command:
   ```text
   uvicorn app.main:app --host 0.0.0.0 --port $PORT
   ```
3. Configure Environment Variables:
   - `ENVIRONMENT=production`
   - `ALLOWED_ORIGINS=https://tarvyom-satcom.vercel.app` (replace with your actual deployed frontend URL)
4. Health check path: `/health`.

---

## 3. Verification Checklist Before Going Live

- [ ] V1 (`https://adaptive-satcom.vercel.app/`) remains online and unchanged.
- [ ] V2 `/health` returns `{"status": "ok", "service": "tarvyom-v2-api", ...}`.
- [ ] CORS allows only V2 origins and local V2 dev ports (`http://localhost:5174`).
- [ ] No API keys, CDS tokens, or `.env` files are committed.
