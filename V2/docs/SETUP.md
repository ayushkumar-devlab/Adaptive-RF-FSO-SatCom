# TARVYOM V2 — Local Setup Instructions

All V2 commands run inside `D:\SATCom_Project\V2\` without touching V1 files.

---

## 1. Backend Setup (FastAPI)

From `D:\SATCom_Project\V2\backend`:

```powershell
# Using the existing workspace Python 3.10+ environment (or create a dedicated V2 venv)
..\..\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Copy environment template if customizing CORS/port
copy .env.example .env

# Run the V2 backend on port 8001 (avoids conflict with V1 port 8000)
..\..\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8001
```

Verify health endpoint (includes `dataset_readiness` for local ERA5 availability without exposing filesystem paths):

```powershell
Invoke-RestMethod http://127.0.0.1:8001/health
```

Run backend tests:

```powershell
..\..\.venv\Scripts\pytest.exe tests -v
```

---

## 2. Frontend Setup (React + TypeScript + Vite)

From `D:\SATCom_Project\V2\frontend`:

```powershell
npm install
copy .env.example .env
npm run dev
```

By default, Vite serves the V2 frontend on `http://localhost:5174` (separate from V1's `5173`).

Build for production verification:

```powershell
npm run build
```
