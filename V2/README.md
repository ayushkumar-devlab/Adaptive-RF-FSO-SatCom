# TARVYOM (Version 2)

**Intelligent Links. Beyond Limits.**

TARVYOM (*Tarang* + *Vyom*) is the independent Version 2 interactive hybrid RF–FSO satellite communication platform (`D:\SATCom_Project\V2`).

---

## 1. Strict V1 Isolation

- **V1 remains untouched and operational** at `https://adaptive-satcom.vercel.app/`.
- **Zero shared runtime or deployment config**: All V2 frontend, backend, tests, and documentation live strictly inside `D:\SATCom_Project\V2\`.
- V2 does **not** import or depend on V1's synthetic dataset (`data/hybrid_link_dataset.csv`) or V1's trained `.joblib` model for scientific validation or real-world performance claims.

---

## 2. Product Vision

TARVYOM serves students, general users, ECE engineers, and satellite communication researchers through two dedicated experiences:

- **Explorer Mode**: Intuitive controls, location-based weather exploration, visual RF vs. FSO link comparison, and clear explanations of atmospheric effects.
- **Research Mode**: Full link-budget parameters, RF/FSO channel modelling, ITU-R propagation models, adaptive switching algorithms, BER/SNR analysis, and exportable experiment runs.

---

## 3. Architecture

```text
V2/
├── backend/                # Independent FastAPI service (Python, Pydantic, NumPy, Pandas, SciPy)
│   ├── app/
│   │   ├── main.py         # FastAPI application, CORS, /health, /api/v2/meta
│   │   └── schemas.py      # Strictly typed Pydantic schemas & provenance enums
│   ├── tests/
│   │   └── test_health.py  # Backend unit & endpoint tests
│   ├── .env.example
│   └── requirements.txt
├── docs/
│   ├── DEPLOYMENT.md       # Independent Vercel + backend deployment guide
│   └── SETUP.md            # Local development setup instructions
├── frontend/               # Independent React + TypeScript + Vite + Tailwind CSS app
│   ├── src/
│   │   ├── App.tsx         # TARVYOM landing page & mode preview
│   │   ├── index.css
│   │   └── main.tsx
│   ├── .env.example
│   ├── package.json
│   └── vite.config.ts
└── README.md
```

---

## 4. Scientific Integrity & Data Provenance

Every data output in TARVYOM is tagged with one of six explicit provenance categories:

1. **Observed** — Ground-station or instrument measurements (subject to access/licensing)
2. **Reanalysis** — Gridded historical atmospheric reanalysis (e.g., ERA5)
3. **Satellite-derived** — Remote-sensing products (e.g., NASA MODIS cloud products)
4. **Modelled** — Physics/empirical propagation estimates (e.g., ITU-R models)
5. **Simulated** — Synthetic Monte Carlo or link-budget sweeps
6. **Forecast** — Predictive model outputs evaluated against persistence baselines

Modelled or simulated outputs are never presented as measured link performance.
