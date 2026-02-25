"""
main.py — FastAPI backend for CrewSearch.
Routes: /api/search, /api/batch, /api/batch/{id}, /api/logs/{id}
"""

import os
import uuid
import asyncio
import json
import time
from typing import Optional
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

import pandas as pd
from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from dotenv import load_dotenv

from agents import (
    run_person_search,
    get_log_collector,
    cleanup_log_collector,
    validate_api_key,
    classify_error,
)

load_dotenv()

# ── Rate Limiting ──────────────────────────────────────────────────────

MAX_CONCURRENT = 3
_semaphore = asyncio.Semaphore(MAX_CONCURRENT)
_executor = ThreadPoolExecutor(max_workers=MAX_CONCURRENT)
_active_searches = 0  # Track active search count

# ── Batch Job Storage (in-memory) ─────────────────────────────────────

_batch_jobs: dict[str, dict] = {}

# ── App Setup ──────────────────────────────────────────────────────────

app = FastAPI(
    title="CrewSearch API",
    description="Intelligence-Gathering & Person Discovery Pipeline",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Request/Response Models ────────────────────────────────────────────

class SearchRequest(BaseModel):
    title: str
    company: str


class SearchResult(BaseModel):
    first_name: str
    last_name: str
    title: str
    company: str
    source_url: str
    confidence_score: float
    status: str
    error: Optional[str] = None
    error_type: Optional[str] = None


class BatchStatus(BaseModel):
    batch_id: str
    status: str  # processing, completed, failed
    total: int
    completed: int
    results: list[SearchResult]


# ── Endpoints ──────────────────────────────────────────────────────────

@app.get("/")
async def root():
    return {
        "service": "CrewSearch API",
        "version": "1.0.0",
        "endpoints": {
            "search": "POST /api/search",
            "search_with_logs": "POST /api/search-with-logs",
            "batch": "POST /api/batch",
            "batch_status": "GET /api/batch/{batch_id}",
            "logs": "GET /api/logs/{task_id}",
            "validate_key": "GET /api/validate-key",
            "health": "GET /api/health",
        },
    }


@app.post("/api/search", response_model=SearchResult)
async def search_person(request: SearchRequest):
    """
    Search for a single person by title and company.
    Returns the identified person with confidence score.
    """
    global _active_searches

    if not request.title or not request.company:
        raise HTTPException(status_code=400, detail="Both 'title' and 'company' are required.")

    # Check if we're at capacity
    if _active_searches >= MAX_CONCURRENT:
        raise HTTPException(
            status_code=429,
            detail=f"Server is at maximum capacity ({MAX_CONCURRENT} concurrent searches). Please try again shortly.",
        )

    task_id = str(uuid.uuid4())

    try:
        _active_searches += 1
        async with _semaphore:
            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(
                _executor,
                run_person_search,
                request.title.strip(),
                request.company.strip(),
                task_id,
            )
    except Exception as e:
        error_str = str(e)
        classified = classify_error(error_str)
        status_code = 429 if classified["type"] == "rate_limited" else 500
        raise HTTPException(status_code=status_code, detail=classified["message"])
    finally:
        _active_searches -= 1

    # Filter to only SearchResult fields (result dict may have extra keys)
    valid_fields = set(SearchResult.model_fields.keys())
    return SearchResult(**{k: v for k, v in result.items() if k in valid_fields})


@app.post("/api/search-with-logs")
async def search_person_with_logs(request: SearchRequest):
    """
    Start a search and return the task_id immediately.
    The client can then stream logs via /api/logs/{task_id}
    and poll for the result via /api/result/{task_id}.
    """
    if not request.title or not request.company:
        raise HTTPException(status_code=400, detail="Both 'title' and 'company' are required.")

    task_id = str(uuid.uuid4())

    # Initialize log collector
    get_log_collector(task_id)

    # Store the task in batch jobs for result retrieval
    _batch_jobs[task_id] = {
        "status": "processing",
        "total": 1,
        "completed": 0,
        "results": [],
        "title": request.title.strip(),
        "company": request.company.strip(),
    }

    # Run in background
    async def _run():
        try:
            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(
                _executor,
                run_person_search,
                request.title.strip(),
                request.company.strip(),
                task_id,
            )
            _batch_jobs[task_id]["results"] = [result]
            _batch_jobs[task_id]["completed"] = 1
            _batch_jobs[task_id]["status"] = "completed"
        except Exception as e:
            classified = classify_error(str(e))
            _batch_jobs[task_id]["status"] = "failed"
            _batch_jobs[task_id]["results"] = [{
                "first_name": "Error", "last_name": "Error",
                "title": request.title, "company": request.company,
                "source_url": "", "confidence_score": 0.0,
                "status": "error", "error": classified["message"],
                "error_type": classified["type"],
            }]

    asyncio.create_task(_run())

    return {"task_id": task_id, "status": "processing"}


@app.get("/api/result/{task_id}")
async def get_result(task_id: str):
    """Get the result of a single search by task_id."""
    if task_id not in _batch_jobs:
        raise HTTPException(status_code=404, detail="Task not found")

    job = _batch_jobs[task_id]
    # Filter results to SearchResult fields for consistency
    valid_fields = set(SearchResult.model_fields.keys())
    safe_results = [
        {k: v for k, v in r.items() if k in valid_fields}
        for r in job["results"]
    ]
    return {
        "status": job["status"],
        "results": safe_results,
    }


@app.post("/api/batch")
async def batch_process(file: UploadFile = File(...)):
    """
    Upload a CSV or Excel file for batch processing.
    The file must have 'Title' and 'Company Name' columns.
    Returns a batch_id to track progress.
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided.")

    ext = file.filename.rsplit(".", 1)[-1].lower()
    if ext not in ("csv", "xlsx", "xls"):
        raise HTTPException(
            status_code=400,
            detail="Only CSV and Excel (.xlsx, .xls) files are supported.",
        )

    # Read file
    try:
        contents = await file.read()
        if ext == "csv":
            import io
            df = pd.read_csv(io.BytesIO(contents))
        else:
            import io
            df = pd.read_excel(io.BytesIO(contents))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to read file: {str(e)}")

    # Validate columns
    columns = [c.strip() for c in df.columns]
    df.columns = columns

    # Try to find the right column names (flexible matching)
    title_col = None
    company_col = None
    
    for col in columns:
        col_lower = col.lower().strip()
        if col_lower in ("title", "designation", "role", "position", "job title"):
            title_col = col
        elif col_lower in ("company name", "company", "organization", "org"):
            company_col = col

    if not title_col or not company_col:
        raise HTTPException(
            status_code=400,
            detail=f"File must have 'Title' and 'Company Name' columns. Found: {columns}",
        )

    # Create batch job
    batch_id = str(uuid.uuid4())
    rows = df[[title_col, company_col]].dropna().to_dict("records")

    _batch_jobs[batch_id] = {
        "status": "processing",
        "total": len(rows),
        "completed": 0,
        "results": [],
    }

    # Initialize log collector for batch
    get_log_collector(batch_id)

    # Process in background
    async def _process_batch():
        collector = get_log_collector(batch_id)
        collector.add_log(f"📦 Batch started: {len(rows)} entries to process")

        for i, row in enumerate(rows):
            title = str(row[title_col]).strip()
            company = str(row[company_col]).strip()

            collector.add_log(f"\n{'━' * 50}")
            collector.add_log(f"📌 [{i + 1}/{len(rows)}] Searching: {title} @ {company}")
            collector.add_log(f"{'━' * 50}")

            try:
                async with _semaphore:
                    loop = asyncio.get_running_loop()
                    result = await loop.run_in_executor(
                        _executor,
                        run_person_search,
                        title,
                        company,
                        batch_id,
                    )
            except Exception as e:
                result = {
                    "first_name": "Error",
                    "last_name": "Error",
                    "title": title,
                    "company": company,
                    "source_url": "",
                    "confidence_score": 0.0,
                    "status": "error",
                    "error": str(e),
                }

            _batch_jobs[batch_id]["results"].append(result)
            _batch_jobs[batch_id]["completed"] = i + 1

            collector.add_log(
                f"✅ [{i + 1}/{len(rows)}] Result: "
                f"{result.get('first_name', '?')} {result.get('last_name', '?')} "
                f"(confidence: {result.get('confidence_score', 0.0)})"
            )

        _batch_jobs[batch_id]["status"] = "completed"
        collector.add_log(f"\n🏁 Batch complete! {len(rows)} entries processed.")

    asyncio.create_task(_process_batch())

    return {"batch_id": batch_id, "total": len(rows), "status": "processing"}


@app.get("/api/batch/{batch_id}")
async def get_batch_status(batch_id: str):
    """Get the status and results of a batch job."""
    if batch_id not in _batch_jobs:
        raise HTTPException(status_code=404, detail="Batch job not found.")

    job = _batch_jobs[batch_id]
    # Filter result dicts to only include fields that SearchResult expects
    valid_fields = set(SearchResult.model_fields.keys())
    safe_results = [
        SearchResult(**{k: v for k, v in r.items() if k in valid_fields})
        for r in job["results"]
    ]
    return BatchStatus(
        batch_id=batch_id,
        status=job["status"],
        total=job["total"],
        completed=job["completed"],
        results=safe_results,
    )


@app.get("/api/logs/{task_id}")
async def stream_logs(task_id: str):
    """
    Server-Sent Events endpoint for streaming agent logs.
    The client connects and receives log lines in real-time.
    """
    collector = get_log_collector(task_id)

    async def event_generator():
        last_index = 0
        idle_count = 0
        max_idle = 300  # 5 minutes max idle

        while idle_count < max_idle:
            logs = collector.get_logs()

            if last_index < len(logs):
                for log in logs[last_index:]:
                    yield f"data: {json.dumps({'log': log})}\n\n"
                last_index = len(logs)
                idle_count = 0
            else:
                idle_count += 1

            # Check if the job is done
            job = _batch_jobs.get(task_id)
            if job and job["status"] in ("completed", "failed"):
                # Send remaining logs
                logs = collector.get_logs()
                for log in logs[last_index:]:
                    yield f"data: {json.dumps({'log': log})}\n\n"
                yield f"data: {json.dumps({'status': job['status'], 'done': True})}\n\n"
                return  # Exit cleanly — don't send a second done event

            await asyncio.sleep(0.5)

        # Only reached if idle timeout expires (no job completion)
        yield f"data: {json.dumps({'done': True, 'status': 'timeout'})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ── Health Check & Validation ─────────────────────────────────────────

@app.get("/api/validate-key")
async def validate_key():
    """
    Validate the configured Gemini API key by making a lightweight test call.
    Call this BEFORE running a search to check if the key works.
    """
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(_executor, validate_api_key)
    return result


@app.get("/api/health")
async def health_check():
    api_key = os.getenv("GOOGLE_API_KEY", "")
    return {
        "status": "healthy",
        "api_key_configured": bool(api_key) and api_key != "your_google_gemini_api_key_here",
        "api_key_preview": f"{api_key[:8]}...{api_key[-4:]}" if len(api_key) > 12 else "not set",
        "max_concurrent": MAX_CONCURRENT,
        "active_searches": _active_searches,
        "queue_available": MAX_CONCURRENT - _active_searches,
    }
