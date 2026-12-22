# SBAR Nursing Handover

Nurse-to-nurse shift handover for **AIIMS Bibinagar, Hyderabad**. Outgoing nursing officers complete structured **SBAR** notes (Situation, Background, Assessment, Recommendation); the incoming officer on the next shift receives the ward.

Hospital-wide shifts are morning (08:00–13:59), afternoon (14:00–19:59), and evening (20:00–07:59). Several nurses can cover one ward shift, and patients can be allocated to one of them. The next nurse gets the previous SBAR as an editable draft and cannot change the outgoing note. Staff nurses can raise escalations; only supervisors and above can resolve them.

## Stack

- Frontend: React + Vite + TypeScript (`frontend/`)
- Backend: FastAPI + SQLAlchemy (`backend/`)
- Default database: SQLite (`backend/sbar.db`, created on first run)
- AI: Gemini (optional). Without a key, summary generation uses a local fallback. Voice uses Gemini audio transcription; optional Google Cloud Speech **medical_dictation**.

## Run locally

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # add GEMINI_API_KEY for live AI + voice
uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173). The Vite proxy forwards `/api` to port 8000.

### Docker

```bash
docker compose up --build
```

## Run online (Render)

GitHub only stores the code. Render builds one public URL that serves the React app and the API together.

1. Push this repo to GitHub (already: `https://github.com/DevNarang/SBAR_Handover`).
2. Open [Render Dashboard](https://dashboard.render.com/) and sign in with GitHub.
3. **New → Blueprint** and select `SBAR_Handover`. Render reads `render.yaml`.
4. When prompted, paste `GEMINI_API_KEY` (optional; leave blank to use the local AI fallback) and `SUPER_ADMIN_PASSWORD` (required for the seeded Super Admin).
5. Create the service and wait until the deploy is live. Open the `*.onrender.com` URL.

The free instance sleeps when idle, so the first load after a pause can take a minute. SQLite on the free plan is wiped when the service is rebuilt or migrated, so treat it as a demo, not a production hospital record.

To deploy without a Blueprint: **New → Web Service** → this repo → Docker, with the root `Dockerfile`.

## Accounts

There are no demo nurses or census. Super Admin is seeded on first run (credentials are issued separately, not stored in this README). Everyone else signs up and waits for approval.

| Role | How they get in |
|------|-----------------|
| Super Admin | Seeded account; issued privately |
| Department Admin | Sign up → Super Admin approves |
| Nurse | Sign up (pick department + ward) → that department’s Admin approves |

Create wards before nurses can join: Super Admin uses **Admin**; a Department Admin uses **Wards** (own department only). Then approve the nurse and roster the shift. Pending users only see the awaiting-approval screen. Shift times and saved timestamps use **IST (Asia/Kolkata)**.

QA test cases: see `TEST_CASES.md`.

## AI (Gemini)

Voice-to-text and SBAR drafts go through **Google Gemini**, not OpenAI.

1. Create a key in [Google AI Studio](https://aistudio.google.com/apikey).
2. Set `GEMINI_API_KEY` in `backend/.env`.
3. Restart the API.

Default model: `gemini-3.5-flash-lite` (`GEMINI_MODEL`). The transcription prompt is written for **clinical dictation** (drug names, vitals, SBAR language).

### AI Assistant

**AI Assistant** (`/ai`) summarises one patient or a whole ward and answers a question about those records. It never changes a clinical record.

| Setting | Default | Effect |
|---------|---------|--------|
| `AI_EXTERNAL_ENABLED` | `false` | Off: summaries are arranged from the recorded fields on this server, marked **Basic (AI offline)**. Nothing is sent out. |
| | `true` | De-identified records go to Gemini (also needs `GEMINI_API_KEY`). **Turn on for real patients only after AIIMS approves it.** |

- Counts, vitals, risk, allergies and the patient list always come from the database, never from the model.
- Before a call, patient names become `P01`, `P02`…, and MRNs, staff names, phone numbers and emails are removed, including inside free text and the question. This is pattern-based: a misspelt name or a relative’s name typed in a note can still get through.
- Statements without a real source record are dropped. After one retry, a bad or late reply is replaced by the Basic version.
- Each person can make 10 summaries in 5 minutes. Summaries, PDF downloads and reported mistakes are audited.
- `AI_EXTERNAL_ENABLED` covers the AI Assistant only. The older **AI draft** button on the SBAR form and voice dictation use Gemini whenever `GEMINI_API_KEY` is set.

### Google’s medical speech models

Gemini itself does not ship a separate “Medical Gemini STT” API. Google’s dedicated medical speech models are on **Cloud Speech-to-Text**:

| Model | Use |
|-------|-----|
| `medical_dictation` | One clinician dictating notes (best for SBAR voice fields) |
| `medical_conversation` | Two-speaker clinician–patient dialogue |

To use them: enable Speech-to-Text on a GCP project, put an API key in `GOOGLE_STT_API_KEY`, set `STT_PROVIDER=google_medical`, and restart. Browser recordings are WebM/Opus; if medical STT rejects that encoding, the app falls back to Gemini.

MedGemma is a separate **text/image** medical model (not audio). It is not used for voice-to-text.

## v1 vs Phase 2 (offline)

**v1 (what you have now)** needs a working internet connection. Handovers save to the hospital server as you type. If Wi‑Fi drops, you cannot keep working in the app.

**Phase 2 offline sync** (not built yet) would let a ward tablet keep a local copy of the patient list and draft SBARs, then upload when the network returns. That was explicitly deferred so v1 could ship AI without also building conflict-merge, encrypted local storage, and a service worker.

Not in v1: offline sync, EMR integration, SSO.

## Production notes

- Change `SECRET_KEY` (Render Blueprint generates one).
- Point `DATABASE_URL` at PostgreSQL (SQLAlchemy URL) and install `psycopg2-binary` if you leave SQLite.
- Keep `GEMINI_API_KEY` on the server only (already proxied). Do not commit `.env`.
- Put TLS in front of the API and static UI (Render provides HTTPS).
