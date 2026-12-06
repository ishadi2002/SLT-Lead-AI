# SLT Lead Qualification System (SLT Lead AI)

An AI- and rule-assisted lead qualification web application built for **SLT Digital Lab** to evaluate, filter, and export high-intent campaign leads across **Education**, **Business**, and **Broadband** categories. It supports weekly Excel workbook uploads (`.xlsx`) and **Meta Lead Ads Webhook** integration.

---

## Project Structure & File Overview

```text
SLT-Lead-AI/
├── backend/
│   ├── main.py                        # FastAPI application entry point and API routes
│   ├── engine.py                      # Core lead parsing, deduplication, qualification orchestration, and export logic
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
├── .gitignore                         # Ignored files and folders for Git
└── README.md                          # Project overview and documentation



1. Backend (FastAPI via Uvicorn on Port 8001)
cd C:\Users\ishad\SLT-Lead-AI
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\backend\.venv\Scripts\Activate.ps1
uvicorn backend.main:app --reload --port 8001


2. Frontend (Vite + React on Port 5173)
cd frontend
npm run dev


3. Meta Webhook Exposure with ngrok (When Testing Webhooks)
ngrok http 8000

4.docker Container
docker compose up -d --build --force-recreate backend