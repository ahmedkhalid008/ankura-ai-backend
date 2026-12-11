<div align="center">
  <h1>ANKURA AI (অঙ্কুর AI) — FastAPI Backend</h1>
  <p><strong>Production REST API for Bangladesh's Bangla-First Smart Agriculture Platform</strong></p>
  <p><em>Team মাটির সাথী (Matir Sathi) • Built with FastAPI, SQLAlchemy, Pillow/NumPy, Open-Meteo &amp; BARC/BRRI/DAE RAG</em></p>

  <p>
    <a href="https://ankura-ai-backend.onrender.com/docs">
      <img src="https://img.shields.io/badge/Swagger_Docs-Render-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="Swagger Docs" />
    </a>
    <a href="https://ankura-ai.vercel.app/">
      <img src="https://img.shields.io/badge/Live_Frontend-Vercel-00C853?style=for-the-badge&logo=vercel&logoColor=white" alt="Live Frontend" />
    </a>
    <img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
    <img src="https://img.shields.io/badge/PostgreSQL-Supabase-336791?style=for-the-badge&logo=postgresql&logoColor=white" alt="Supabase PostgreSQL" />
  </p>
</div>

---

## Live Links

- **Interactive Swagger UI:** [https://ankura-ai-backend.onrender.com/docs](https://ankura-ai-backend.onrender.com/docs)
- **ReDoc Documentation:** [https://ankura-ai-backend.onrender.com/redoc](https://ankura-ai-backend.onrender.com/redoc)
- **Connected Frontend:** [https://ankura-ai.vercel.app/](https://ankura-ai.vercel.app/)

---

## Production Architecture

```text
ankura-ai-backend/
├── app/
│   ├── main.py                  # FastAPI entry point, CORS, lifespan schema migration & seeding
│   ├── database.py              # SQLAlchemy engine (SQLite default / PostgreSQL-Supabase override)
│   ├── models.py                # ORM models: FarmerProfile, ExpenseEntry, PestOutbreak
│   ├── schemas.py               # Pydantic v2 request/response contracts
│   ├── routers/
│   │   ├── weather.py           # Open-Meteo hyperlocal weather + Bangla spray/irrigation advice
│   │   ├── agritube.py          # Agriculture-only video guardrail + YouTube Data API v3
│   │   ├── khata.py             # Krishi Khata expense persistence, Bangla classification & ROI
│   │   ├── fertilizer.py        # Deterministic BARC AEZ fertilizer & split-dose calculator
│   │   ├── doctor.py            # AI Crop Doctor image upload endpoint
│   │   ├── assistant.py         # Bangla Agri-Assistant RAG endpoint
│   │   └── radar.py             # Haversine 5 km Pest Radar & DAM AgriBazar market prices
│   └── services/
│       ├── vision_service.py    # Pillow + NumPy leaf analyzer (ONNX MobileNetV3-ready interface)
│       └── rag_service.py       # BARC/BRRI/DAE chunk scorer + optional Gemini/Groq synthesis
├── data/
│   └── barc_dae_knowledge.json  # Curated Bangla/English BARC, BRRI & DAE agronomic corpus
├── requirements.txt
└── .env.example
```

---

## Database Schema (`app/models.py`)

Supports local **SQLite** (`sqlite:///./ankura.db`) out of the box and **Supabase PostgreSQL** via `DATABASE_URL` (`postgresql://...` or `postgres://...` auto-normalized for SQLAlchemy 2.x).

| Table | Model | Key Columns | Purpose |
| :--- | :--- | :--- | :--- |
| `farmer_profiles` | `FarmerProfile` | `id`, `name`, `district`, `land_size`, `bigha_count`, `soil_type`, `primary_crop`, `created_at`, `updated_at` | Stores farmer AEZ, soil type, and bigha context for personalized calculations. |
| `expense_entries` | `ExpenseEntry` | `id`, `farmer_id` (FK), `title`, `category`, `amount`, `date_label`, `created_at` | Persists Krishi Khata expenses with auto-classified Bangla categories (`সার`, `বীজ`, `সেচ`, `যন্ত্র ও শ্রম`). |
| `pest_outbreaks` | `PestOutbreak` | `id`, `district`, `crop`, `disease`, `severity`, `confidence`, `distance_km`, `direction`, `reported_count`, `advisory_bn`, `latitude`, `longitude`, `reported_at` | Stores anonymized community pest outbreaks for Haversine radius filtering. |

---

## REST API Endpoint Reference

| Method | Endpoint | Query / Body Parameters | Response & Behavior |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | — | Service status, Bangla welcome message, and endpoint directory. |
| `GET` | `/health` | — | Lightweight uptime health check (`{"status": "healthy"}`). |
| `GET` | `/api/weather` | `district` (e.g. `গাজীপুর (AEZ-28)`) | Fetches live Open-Meteo temperature, humidity, wind speed, rain probability, and Bangla spraying/irrigation advice for 6 AEZ districts. |
| `GET` | `/api/agritube` | `q`, `category` (`all` \| `disease` \| `fertilizer` \| `modern`) | Enforces agriculture-only query guardrail (HTTP `400` in Bangla for non-farming queries); queries YouTube Data API v3 or returns curated AIS/BARI/BRRI fallback videos. |
| `POST` | `/api/assistant/ask` | JSON: `{ question, district, soil_type, land_size }` | Retrieves top BARC/BRRI/DAE chunks via `rag_service.py`; synthesizes grounded Bangla guidance via Gemini/Groq when keys are set, or deterministic cited RAG otherwise. |
| `POST` | `/api/doctor/diagnose` | `multipart/form-data`: `file` (image), `crop_type` (`rice` \| `tomato` \| `potato`) | Analyzes leaf coverage, green chlorophyll, chlorosis, and dark lesion ratios using Pillow + NumPy; enforces `<70%` chemical safety guardrail. |
| `GET` | `/api/khata` | Optional `bigha`, `farmer_id` | Returns persisted expenses (newest first) plus ROI summary (`total_expense`, `estimated_gross_revenue`, `net_estimated_profit`, `roi_percentage`, `category_breakdown`). |
| `POST` | `/api/khata` | JSON: `{ title, amount?, category?, date_label? }` | Extracts numeric amount from Bangla/English text if omitted, auto-classifies category, persists entry, and returns updated ROI summary. |
| `GET` | `/api/fertilizer` | `crop`, `bigha`, `soil_type` | Computes deterministic BARC AEZ doses (Urea, TSP, MoP, Gypsum, Zinc in kg) adjusted for `Loam`, `Clay`, or `Sandy Loam` with Bangla split-dose instructions. |
| `GET` | `/api/radar/outbreaks` | `district`, `radius_km` (default `5`) | Filters anonymized `PestOutbreak` rows within `radius_km` using the Haversine great-circle distance formula. |
| `POST` | `/api/radar/outbreaks` | JSON: `{ district, crop, disease, severity?, confidence?, latitude?, longitude? }` | Persists an anonymized pest outbreak report and computes distance/bearing from the district center. |
| `GET` | `/api/bazar/prices` | `district` | Returns district-adjusted DAM wholesale vs. local haat crop prices (Boro Rice, Potato, Tomato, Mustard) with 7-day trends and Bangla sell/hold advice. |

---

## Built-In Safety Guardrails

1. **AI Crop Doctor `<70%` Confidence Guardrail (`app/services/vision_service.py`):**
   - If uploaded imagery has insufficient leaf coverage (`<14%`), ambiguous/weak symptom signals, or `confidence < 70`, the backend sets `low_confidence: true`, **withholds all chemical pesticide recommendations** (`chemical_advice: null`), and returns an explicit Bangla `safety_warning_bn` advising the farmer to consult their local Sub-Assistant Agriculture Officer (**উপ-সহকারী কৃষি কর্মকর্তা / SAAO**).
   - Designed behind `BaseLeafVisionBackend` so a trained MobileNetV3 `.onnx` model (`ONNXMobileNetV3Backend`) can be plugged in seamlessly.

2. **AgriTube Farming-Only Query Guardrail (`app/routers/agritube.py`):**
   - Rejects non-agricultural queries (e.g., sports, entertainment, unrelated topics) with **HTTP `400`** and the Bangla message: `"AgriTube গার্ডরেইল: শুধুমাত্র কৃষি, ফসল, মাটি ও রোগবালাই বিষয়ক ভিডিও অনুসন্ধান করা যাবে।"`.

---

## Environment Variables

Configure via `.env` locally or environment settings on Render (see [.env.example](./.env.example)):

| Variable | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `APP_ENV` | No | `development` | Runtime environment (`development` or `production`). |
| `DATABASE_URL` | No | `sqlite:///./ankura.db` | SQLite path or Supabase PostgreSQL connection URI (`postgresql://...`). |
| `GEMINI_API_KEY` | No | `""` | Optional Google Gemini API key for Bangla RAG synthesis (deterministic BARC/BRRI/DAE fallback if unset). |
| `GROQ_API_KEY` | No | `""` | Optional Groq API key for Llama-based Bangla RAG synthesis when Gemini is unset. |
| `YOUTUBE_API_KEY` | No | `""` | Optional YouTube Data API v3 key for live AgriTube search (curated AIS/BARI/BRRI fallback if unset). |

---

## Local Setup

```bash
# 1. Clone the repository
git clone https://github.com/ahmedkhalid008/ankura-ai-backend.git
cd ankura-ai-backend

# 2. Create and activate virtual environment
python -m venv venv
# Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# macOS / Linux:
# source venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Copy environment template and customize as needed
cp .env.example .env

# 5. Run the FastAPI server
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) to test all endpoints interactively.

---

## Deploying to Render + Supabase PostgreSQL

1. **Create a Supabase Project:**
   - Copy the PostgreSQL connection string (Transaction/Session Pooler URI recommended for IPv4 compatibility on Render).
   - URL-encode special characters in the database password (e.g., `@` -> `%40`).
2. **Create a Render Web Service:**
   - Connect the `ankura-ai-backend` GitHub repository.
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Environment Variables:** Set `APP_ENV=production`, `DATABASE_URL=<supabase-uri>`, and optionally `GEMINI_API_KEY`, `GROQ_API_KEY`, `YOUTUBE_API_KEY`.
3. **Connect Frontend:**
   - Set `VITE_API_BASE_URL=https://ankura-ai-backend.onrender.com` in Vercel project environment variables.
