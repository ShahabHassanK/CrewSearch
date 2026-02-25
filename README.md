# CrewSearch

**AI-Powered Person Discovery Pipeline**

Find anyone's name by their job title and company using a multi-agent AI system.  
Given inputs like **"CEO"** + **"Tesla"**, CrewSearch returns **"Elon Musk"** with a confidence score and source URL.

<div align="center">

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React_18-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev)
[![CrewAI](https://img.shields.io/badge/CrewAI-Multi_Agent-7C3AED?style=for-the-badge)](https://crewai.com)
[![Groq](https://img.shields.io/badge/Groq-LLM_Inference-F55036?style=for-the-badge)](https://groq.com)
[![Tailwind](https://img.shields.io/badge/Tailwind_CSS-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)](https://tailwindcss.com)

</div>

---

## Table of Contents

- [Overview](#overview)
- [How It Works](#how-it-works)
- [Multi-Agent System](#multi-agent-system)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Configuration](#configuration)
- [Running the Application](#running-the-application)
- [Using the Application](#using-the-application)
- [API Reference](#api-reference)
- [Output Format](#output-format)
- [Models & Providers](#models--providers)
- [Troubleshooting](#troubleshooting)
- [License](#license)

---

## Overview

CrewSearch solves a straightforward problem: **given a company name and a job title, find the person who holds that role.**

Direct scraping of platforms like LinkedIn is blocked behind authentication walls. CrewSearch takes a different approach — it deploys three AI agents that search the open web via DuckDuckGo, scrape public pages, cross-validate findings across multiple sources, and return a structured result with a confidence score.

### Why Multi-Agent?

A single LLM call cannot reliably find a person's name from the web. CrewSearch breaks the task into three specialized stages — **search**, **validate**, and **report** — each handled by a dedicated agent. This separation produces significantly more accurate and verifiable results than a single-pass approach.

### Key Features

- **3-Agent Pipeline** — Researcher, Validator, and Reporter work sequentially
- **Web Search + Scraping** — Searches DuckDuckGo and scrapes public pages for name mentions
- **Cross-Validation** — Names must appear in 2+ independent sources to be considered reliable
- **Confidence Scoring** — Each result gets a score from 0.0 to 1.0 based on source quality
- **Live Agent Logs** — Real-time streaming of agent activity via Server-Sent Events (SSE)
- **CSV Export** — Download all results as a CSV file
- **Rate-Limit Aware** — Automatic retry with exponential backoff for free-tier API limits
- **Model Fallback Chain** — Automatically tries alternative models if the primary model's rate limit is hit

---

## How It Works

```
User Input                    Multi-Agent Pipeline                           Output
┌──────────────┐    ┌───────────────┐  ┌────────────────┐  ┌────────────┐   ┌──────────────┐
│ Title: "CEO" │───▶│    Lead       │─▶│   Forensic     │─▶│    Data    │──▶│ Name: "Elon  │
│ Company:     │    │  Researcher   │  │   Validator    │  │  Reporter  │   │      Musk"   │
│   "Tesla"    │    └───────────────┘  └────────────────┘  └────────────┘   │ Score: 0.95  │
└──────────────┘     DuckDuckGo         Cross-reference      Format as      │ Source: URL  │
                     Search + Scrape    across sources       clean JSON     └──────────────┘
```

**Step-by-step flow:**

1. User enters a **job title** and **company name** in the web UI
2. The backend creates an asynchronous task and begins streaming live agent logs via SSE
3. **Agent 1 (Lead Researcher)** searches DuckDuckGo with multiple query strategies and scrapes promising pages to find candidate names
4. Output is passed to **Agent 2 (Forensic Validator)** which cross-references the candidate name against additional independent searches
5. **Agent 3 (Data Reporter)** formats the validated result into structured JSON with confidence score
6. The frontend displays the result in a sortable, filterable table with status badges

Each agent runs as a **separate Crew** with a 30-second delay between phases to stay within free-tier rate limits.

---

## Multi-Agent System

CrewSearch uses [CrewAI](https://crewai.com) to orchestrate three specialized agents powered by Groq LLM inference.

### Agent 1 — Lead Researcher

| Property | Details |
|----------|---------|
| **Role** | Find candidate names for the given title and company |
| **Tools** | DuckDuckGo Search, Web Page Scraper |
| **Strategy** | Runs multiple search queries with different phrasings, extracts names from snippets and scraped pages |
| **Max Iterations** | 3 |

**Example queries generated for "CEO at Tesla":**
```
"CEO Tesla"
"Chief Executive Officer Tesla"
"Tesla CEO name current"
```

### Agent 2 — Forensic Validator

| Property | Details |
|----------|---------|
| **Role** | Cross-validate the researcher's findings |
| **Tools** | DuckDuckGo Search, Web Page Scraper |
| **Strategy** | Takes the candidate name from Agent 1 and independently searches for confirmation across different sources |
| **Max Iterations** | 2 |

**Confidence Score Weighting:**

| Source Type | Weight |
|-------------|--------|
| LinkedIn snippets / Official company pages | 0.90 |
| Wikipedia / Crunchbase / Bloomberg | 0.85 |
| Major news (Reuters, BBC, Forbes) | 0.75 |
| Blogs / Minor news sites | 0.60 |
| Forums / Social media | 0.40 |

### Agent 3 — Data Reporter

| Property | Details |
|----------|---------|
| **Role** | Format the final result as structured JSON |
| **Tools** | None (pure LLM reasoning) |
| **Output** | JSON with `first_name`, `last_name`, `title`, `company`, `source_url`, `confidence_score` |
| **Max Iterations** | 1 |

### Phased Execution

To work within Groq's free-tier **token-per-minute (TPM)** limits, the pipeline runs each agent as a separate CrewAI `Crew` with a 30-second inter-phase delay. This prevents the three agents from consuming the entire TPM budget at once.

```
[Agent 1: Research] ──30s delay──▶ [Agent 2: Validate] ──30s delay──▶ [Agent 3: Report]
```

---

## Tech Stack

### Backend

| Technology | Version | Purpose |
|------------|---------|---------|
| Python | 3.10+ | Core language |
| FastAPI | Latest | REST API framework with async support |
| CrewAI | 1.9.x | Multi-agent orchestration framework |
| LiteLLM | Latest | Universal LLM adapter (used internally by CrewAI) |
| Groq | Free tier | LLM inference provider |
| ddgs | 9.x | DuckDuckGo search library |
| BeautifulSoup4 | 4.x | HTML parsing for web scraping |
| httpx | Latest | HTTP client for web requests |
| SSE-Starlette | Latest | Server-Sent Events for live log streaming |
| Pandas | Latest | Data processing and CSV handling |
| Uvicorn | Latest | ASGI server |

### Frontend

| Technology | Version | Purpose |
|------------|---------|---------|
| React | 18.3 | UI framework |
| Vite | 6.x | Build tool and dev server |
| Tailwind CSS | 3.4 | Utility-first CSS framework |
| Lucide React | Latest | Icon library |

### API Keys Required

| Provider | Key | Cost | How to Get |
|----------|-----|------|------------|
| **Groq** | `GROQ_API_KEY` | Free | [console.groq.com/keys](https://console.groq.com/keys) |
| **Google Gemini** *(optional)* | `GOOGLE_API_KEY` | Free | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) |

Only **one** provider is needed. Groq is recommended for its generous free tier.

---

## Project Structure

```
CrewSearch/
├── README.md                         # This file
│
├── backend/
│   ├── .env                          # API keys (not committed to git)
│   ├── requirements.txt              # Python dependencies
│   ├── run.py                        # Server entry point
│   ├── main.py                       # FastAPI routes, CORS, SSE streaming
│   ├── agents.py                     # CrewAI agents, tasks, pipeline logic
│   ├── tools.py                      # DuckDuckGo search + web scraper tools
│   └── utils.py                      # Name parsing and result normalization
│
├── frontend/
│   ├── index.html                    # HTML entry point (loads Google Fonts)
│   ├── package.json                  # Node.js dependencies
│   ├── vite.config.js                # Vite config (API proxy → localhost:8000)
│   ├── tailwind.config.js            # Tailwind CSS theme configuration
│   ├── postcss.config.js             # PostCSS plugins
│   └── src/
│       ├── main.jsx                  # React entry point
│       ├── App.jsx                   # Main application component + state
│       ├── index.css                 # Global styles (Tailwind + custom CSS)
│       └── components/
│           ├── SearchForm.jsx        # Title + Company input form
│           ├── ResultsTable.jsx      # Sortable, filterable results table
│           └── AgentLogs.jsx         # Live terminal-style log viewer (SSE)
```

---

## Prerequisites

Make sure you have the following installed before proceeding:

| Requirement | Minimum Version | Check Command |
|-------------|-----------------|---------------|
| Python | 3.10+ | `python --version` |
| Node.js | 18+ | `node --version` |
| npm | 9+ | `npm --version` |
| Git | Any | `git --version` |

You also need a **Groq API key** (free). See [Configuration](#configuration) below.

---

## Installation

### Step 1 — Clone the Repository

```bash
git clone https://github.com/your-username/CrewSearch.git
cd CrewSearch
```

### Step 2 — Set Up the Backend

```bash
cd backend

# Create a Python virtual environment
python -m venv venv

# Activate the virtual environment
# Windows (PowerShell):
.\venv\Scripts\activate

# Windows (Command Prompt):
venv\Scripts\activate.bat

# macOS / Linux:
source venv/bin/activate

# Install Python dependencies (may take 3–5 minutes)
pip install -r requirements.txt
```

### Step 3 — Set Up the Frontend

Open a **new terminal** window:

```bash
cd frontend

# Install Node.js dependencies
npm install
```

---

## Configuration

### Create the `.env` file

Inside the `backend/` directory, create a file named `.env`:

```env
# ── Groq (Recommended — Free Tier) ──────────────────
GROQ_API_KEY=gsk_your_groq_api_key_here
LLM_PROVIDER=groq

# ── Google Gemini (Alternative Provider) ─────────────
# Uncomment these lines to use Gemini instead of Groq:
# GOOGLE_API_KEY=your_google_api_key_here
# LLM_PROVIDER=gemini
```

### How to Get a Groq API Key

1. Go to [console.groq.com](https://console.groq.com)
2. Sign up for a free account (Google/GitHub sign-in supported)
3. Click **API Keys** in the left sidebar
4. Click **Create API Key**
5. Copy the key (starts with `gsk_`) and paste it into your `.env` file

### Environment Variables Reference

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `GROQ_API_KEY` | Yes (if using Groq) | — | Your Groq API key |
| `GOOGLE_API_KEY` | Yes (if using Gemini) | — | Your Google AI Studio API key |
| `LLM_PROVIDER` | No | Auto-detected | Force provider: `groq` or `gemini` |

If `LLM_PROVIDER` is not set, the app auto-detects: if `GROQ_API_KEY` is present, it uses Groq; otherwise it falls back to Gemini.

---

## Running the Application

You need **two terminals** running at the same time.

### Terminal 1 — Start the Backend

```bash
cd backend

# Activate virtual environment (Windows PowerShell)
.\venv\Scripts\activate

# Start the FastAPI server
python run.py
```

You should see:

```
═══════════════════════════════════════════════════════
  CrewSearch — Person Discovery Pipeline
  Starting backend server...
═══════════════════════════════════════════════════════

INFO:     Uvicorn running on http://0.0.0.0:8000
```

The backend is now running at **http://localhost:8000**.

### Terminal 2 — Start the Frontend

```bash
cd frontend

# Start the Vite dev server
npm run dev
```

You should see:

```
  VITE v6.x.x  ready in XXXms

  ➜  Local:   http://localhost:5173/
```

The frontend is now running at **http://localhost:5173**.

### Open in Browser

Go to **http://localhost:5173** in your browser. The frontend automatically proxies all API requests to the backend.

---

## Using the Application

### Searching for a Person

1. Enter a **Designation / Title** — e.g., `CEO`, `Founder & CMO`, `Chief Technology Officer`
2. Enter a **Company Name** — e.g., `Tesla`, `OpenAI`, `SBC International Services`
3. Click **Search Person**
4. Watch the **Live Agent Logs** panel as the three AI agents work through the pipeline
5. When complete, the result appears in the **Results** table below

### Reading the Results

| Column | Description |
|--------|-------------|
| **Name** | The person's full name (or "Not Found") |
| **Title** | The job title you searched for |
| **Company** | The company you searched for |
| **Confidence** | A color-coded bar showing 0.00 – 1.00 confidence |
| **Status** | Badge: Found (green), Low Confidence (yellow), Not Found (red), Error (red) |
| **Source** | Click to open the source URL where the name was found |

### Sorting and Filtering

- Click any **column header** to sort ascending/descending
- Use the **Filter** text box to search across all result fields
- Click **Export CSV** to download all results

---

## API Reference

### Search for a Person (with live logs)

```http
POST /api/search-with-logs
Content-Type: application/json

{
  "title": "CEO",
  "company": "Tesla"
}
```

**Response:**

```json
{
  "task_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "processing"
}
```

### Stream Live Agent Logs

```http
GET /api/logs/{task_id}
```

Returns a **Server-Sent Events** stream:

```
data: {"log": "PHASE 1: Lead Researcher starting search..."}
data: {"log": "Found candidate: Elon Musk from 3 sources"}
data: {"done": true}
```

### Get Final Result

```http
GET /api/result/{task_id}
```

**Response:**

```json
{
  "status": "completed",
  "results": [
    {
      "first_name": "Elon",
      "last_name": "Musk",
      "title": "CEO",
      "company": "Tesla",
      "source_url": "https://en.wikipedia.org/wiki/Elon_Musk",
      "confidence_score": 0.95,
      "status": "found"
    }
  ]
}
```

### Synchronous Search

```http
POST /api/search
Content-Type: application/json

{
  "title": "CEO",
  "company": "OpenAI"
}
```

Returns the result directly (blocks until the pipeline completes).

---

## Output Format

Each result follows this JSON structure:

```json
{
  "first_name": "string",
  "last_name": "string",
  "title": "string",
  "company": "string",
  "source_url": "string",
  "confidence_score": 0.0,
  "status": "found"
}
```

| Field | Type | Description |
|-------|------|-------------|
| `first_name` | string | Person's first name, or `"Not Found"` |
| `last_name` | string | Person's last name, or `"Not Found"` |
| `title` | string | The job title that was searched |
| `company` | string | The company name that was searched |
| `source_url` | string | URL where the name was found |
| `confidence_score` | float | 0.0 to 1.0 based on source quality and cross-validation |
| `status` | string | `found`, `low_confidence`, `not_found`, or `error` |

### Confidence Score Ranges

| Score | Color | Meaning |
|-------|-------|---------|
| 0.70 – 1.00 | Green | High confidence — verified across multiple sources |
| 0.50 – 0.69 | Yellow | Medium confidence — found but limited verification |
| 0.30 – 0.49 | Orange | Low confidence — single source or partial match |
| 0.00 – 0.29 | Red | Very low — best guess, may be inaccurate |

---

## Models & Providers

### Groq (Default Provider)

CrewSearch uses Groq's free LLM inference tier. The following models are tried in order:

| Model | TPM Limit | Notes |
|-------|-----------|-------|
| `llama-3.3-70b-versatile` | 12,000 | Best quality, primary model |
| `llama-3.1-8b-instant` | 131,000 | Higher throughput, fallback |
| `gemma2-9b-it` | Varies | Second fallback |
| `mixtral-8x7b-32768` | Varies | Third fallback |

If the primary model's rate limit is exceeded, the app automatically falls back to the next model in the chain.

### Google Gemini (Alternative)

If you prefer Google Gemini, set `LLM_PROVIDER=gemini` and provide a `GOOGLE_API_KEY`. Models tried:

| Model | Notes |
|-------|-------|
| `gemini-2.0-flash` | Primary |
| `gemini-2.0-flash-lite` | Fallback |
| `gemini-1.5-flash-002` | Second fallback |
| `gemini-1.5-flash-8b` | Third fallback |

---

## Troubleshooting

### "429 Rate Limit" or "RESOURCE_EXHAUSTED" Errors

This is normal on free-tier APIs. The app handles it automatically with:

- **30-second delays** between agent phases
- **Exponential backoff** retries (up to 5 attempts)
- **Model fallback chain** — automatically tries smaller models

If errors persist, wait 60 seconds and try again. Groq's TPM window resets every minute.

### Search Returns "Not Found" for a Known Person

- The person may not have enough **public web presence** outside LinkedIn
- Try the **full title** (e.g., "Chief Executive Officer" instead of "CEO")
- Try the **official company name** as registered
- Very small or private companies may have limited indexed data

### Backend Won't Start

1. Make sure the virtual environment is **activated** (`venv\Scripts\activate`)
2. Verify all dependencies are installed: `pip install -r requirements.txt`
3. Check that `.env` exists in `backend/` with a valid API key
4. Make sure port **8000** is not already in use

### Frontend Won't Start

1. Confirm Node.js **18+** is installed: `node --version`
2. Run `npm install` in the `frontend/` directory
3. Check that port **5173** is not already in use

### Frontend Can't Connect to Backend

- Both servers must be running **simultaneously**
- The backend must be on port **8000** (the frontend's Vite proxy targets this port)
- Check `frontend/vite.config.js` has the `/api` proxy configured

### "Module not found" or Import Errors

```bash
cd backend
pip install -r requirements.txt
```

If specific packages conflict, install them individually:

```bash
pip install crewai crewai-tools litellm ddgs
```

---

## License

This project is for educational and personal use.
