# SLT Lead Qualification System (SLT Lead AI)

An AI- and rule-assisted lead qualification web application built for **SLT Digital Lab** to evaluate, filter, and export high-intent campaign leads across **Education**, **Business**, and **Broadband** categories. It supports weekly Excel workbook uploads (`.xlsx`), **Meta Lead Ads Webhook** integration (filtered by the official SLT Page ID), SQLite persistence, and CRM lead creation workflows.

**Tech Stack:** FastAPI · Uvicorn · Python · React · Vite · SQLite · Google Gemini AI · Docker

---

## Project Overview

SLT Lead AI streamlines campaign lead ingestion and qualification for SLTMobitel by combining deterministic scoring rules, AI-assisted evaluation, RTOM area mapping, duplicate prevention, and CRM payload mapping (`DMS/REST/LeadCreation`).

- **Multi-category parsing:** Dedicated parsers for Education, Business, and Broadband Excel sheets.
- **Real-time webhook ingestion:** Receives Meta `leadgen` events via HTTPS tunneling (`ngrok`) with official Page ID filtering.
- **CRM integration:** Maps qualified/ingested records to the Siebel/DMS `LeadCreation` payload format with configurable mock/STG modes.
- **Operator dashboard:** React + Vite interface for uploading workbooks, syncing leads, filtering results, and exporting data.

---

## System Architecture

```mermaid
flowchart TD
    M[Meta Lead Ads / Excel Sheets] -->|Webhook / .xlsx| B[FastAPI Backend]
    N[ngrok HTTPS Tunnel] --> B
    B --> E[Engine: Parsers, Dedupe & Scoring]
    E --> DB[(SQLite: slt_leads.db)]
    E --> C[SLT DMS/CRM LeadCreation API]
    F[React + Vite Frontend] <-->|REST API| B
```

---

## Project Structure & File Overview

```text
SLT-Lead-AI/
├── backend/
│   ├── main.py                        # FastAPI application entry point and API routes
│   ├── engine.py                      # Core lead parsing, deduplication, qualification orchestration, and export logic
│   ├── crm_mapper.py                  # Siebel/DMS LeadCreation payload builder and validation
│   ├── parsers/
│   │   ├── __init__.py                # Package initializer for parsers
│   │   ├── common.py                  # Shared parsing, cleaning, and normalization utilities
│   │   ├── education.py               # Parser rules for Education campaign leads
│   │   ├── business.py                # Parser rules for Business campaign leads
│   │   └── broadband.py               # Parser rules for Broadband campaign leads
│   ├── scoring/
│   │   ├── __init__.py                # Package initializer for scoring modules
│   │   ├── rules.py                   # Deterministic rule-based lead qualification logic
│   │   ├── gemini_ai.py               # Google Gemini AI integration for lead evaluation
│   │   └── filters.py                 # Filtering and selection logic for top leads
│   ├── requirements.txt               # Python dependencies for the backend
│   ├── .env                         # Backend environment variables & secrets (excluded from Git)
│   └── .venv/                         # Local Python virtual environment (excluded from Git)
│
├── frontend/
│   ├── index.html                     # Root HTML template for Vite
│   ├── package.json                   # Frontend dependencies and npm scripts
│   ├── package-lock.json              # Exact locked dependency versions
│   ├── .env                         # Frontend environment configuration (excluded from Git)
│   ├── node_modules/                  # Installed Node packages (excluded from Git)
│   └── src/
│       ├── main.jsx                   # React application entry point
│       ├── App.jsx                    # Main UI: category selection, Excel upload, webhook sync, filters & table
│       ├── style.css                  # Dashboard styling
│       └── components/
│           └── SLTMobitelLogo.jsx     # SLTMOBITEL brand logo component
│
├── tests/
│   ├── test_engine.py                 # Unit/integration tests for lead qualification engine
│   ├── test_backend.py                # Tests for backend endpoints and request handling
│   ├── test_real_workbooks.py         # Tests against sample/real Excel workbooks
│   ├── scratch_phone_fallback_check.py# Verification script for phone fallback handling
│   └── scratch_validate_edu.py        # Verification script for education validation rules
│
├── docker-compose.yml                 # Container orchestration config
├── .gitignore                         # Ignored files and folders for Git
└── README.md                          # Project overview and documentation
```

---

## Setup & Running Guide

### 1. Backend (FastAPI via Uvicorn)

```powershell
cd C:\Users\ishad\SLT-Lead-AI
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\backend\.venv\Scripts\Activate.ps1
uvicorn backend.main:app --reload --port 8001
```

> If you run directly from `backend/` using `uvicorn main:app --reload --host 0.0.0.0 --port 8000`, keep your `ngrok` port and frontend API base URL aligned with that port.

### 2. Frontend (Vite + React on Port 5173)

```powershell
cd frontend
npm run dev
```

### 3. Meta Webhook Exposure with ngrok

```powershell
ngrok http 8000
```

Configure the resulting HTTPS callback URL in the Meta App Dashboard (**Webhooks → Page**) as `/api/webhook/facebook` with `FACEBOOK_VERIFY_TOKEN` and subscribe to `leadgen`.

### 4. Docker Container

```bash
docker compose up -d --build --force-recreate backend
```

---

## Environment Configuration (`.env`)

Never commit real tokens, API keys, or `.env` files to Git. Key backend variables include:

```dotenv
OFFICIAL_SLT_PAGE_ID=189891203142
FACEBOOK_VERIFY_TOKEN=REPLACE
META_PAGE_ACCESS_TOKEN=REPLACE
META_GRAPH_VERSION=v27.0

CRM_API_GATEWAY_URL=[https://omniscappstg.slt.lk/slt/ext/mf-dms-leadcreation-rest/DMS/REST/LeadCreation](https://omniscappstg.slt.lk/slt/ext/mf-dms-leadcreation-rest/DMS/REST/LeadCreation)
CRM_API_KEY=REPLACE
CRM_MOCK_MODE=false
```

---

## Key API Endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Service health, token presence, and CRM mock-mode status |
| `GET` | `/api/webhook/facebook` | Meta webhook verification handshake |
| `POST` | `/api/webhook/facebook` | Receive and filter incoming Meta `leadgen` events |
| `GET` | `/api/webhook/leads` | Retrieve persisted social/webhook leads |

---

## Maintainer

- **Intern:** Ishadi Lathinka Rathnayaka (`ishadilathinka@gmail.com`) /Vichakshi Weedagama (`vichakshiyasendri@gmail.com`)
- **Repository:** `https://github.com/SLTDigitalLab/LeadQualification`