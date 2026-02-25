"""
agents.py — CrewAI multi-agent pipeline for person discovery.
Three agents: Lead Researcher, Forensic Validator, Data Reporter.
"""

import os
import re
import json
import time
import asyncio
import logging
from typing import Optional, Callable
from dotenv import load_dotenv

from crewai import Agent, Task, Crew, Process, LLM
from langchain_google_genai import ChatGoogleGenerativeAI

from tools import DuckDuckGoSearchTool, WebScraperTool
from utils import parse_crew_output, normalize_result

load_dotenv()

logger = logging.getLogger(__name__)

# ── LLM Configuration ─────────────────────────────────────────────────

MAX_RETRIES = 5
BASE_RETRY_DELAY = 15  # seconds
MIN_DELAY_BETWEEN_SEARCHES = 2  # seconds between search starts
INTER_PHASE_DELAY = 30  # seconds between agent phases (Groq TPM reset)

# Track request timestamps for self-imposed rate limiting
_request_timestamps: list[float] = []
REQUESTS_PER_MINUTE_LIMIT = 10  # Self-imposed limit (well below Gemini's)


# ── Provider detection ─────────────────────────────────────────────────

def _get_provider() -> str:
    """Determine which LLM provider to use based on env vars."""
    explicit = os.getenv("LLM_PROVIDER", "").strip().lower()
    if explicit in ("groq", "gemini"):
        return explicit
    # Auto-detect: if GROQ_API_KEY is set, prefer Groq
    if os.getenv("GROQ_API_KEY"):
        return "groq"
    return "gemini"


# Gemini models to try in order — if one has zero quota, fall back to the next.
GEMINI_MODEL_FALLBACK_CHAIN = [
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-1.5-flash-002",
    "gemini-1.5-flash-8b",
]

# Groq models to try in order (free tier).
# llama-3.1-8b-instant is first because it has 131K TPM (vs 12K for 70b).
GROQ_MODEL_FALLBACK_CHAIN = [
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "gemma2-9b-it",
    "mixtral-8x7b-32768",
]


def _test_model_quota(api_key: str, model_name: str) -> bool:
    """
    Make a minimal generateContent call to check if the model has actual quota.
    Returns True if the model is usable, False if quota is 0 or model not found.
    """
    import httpx

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/"
        f"models/{model_name}:generateContent?key={api_key}"
    )
    payload = {"contents": [{"parts": [{"text": "hi"}]}]}

    try:
        resp = httpx.post(url, json=payload, timeout=15)
        if resp.status_code == 200:
            return True
        if resp.status_code == 429:
            body = resp.json()
            error_msg = body.get("error", {}).get("message", "")
            # "limit: 0" means zero quota allocated — unusable
            if "limit: 0" in error_msg:
                return False
            # Any other 429 means quota exists but is temporarily exhausted
            return True
        # 404 = model doesn't exist
        return False
    except Exception:
        # Network issues — assume model might work, let main flow handle it
        return True


def _get_groq_llm(collector=None):
    """Create a Groq LLM instance using CrewAI's native LiteLLM integration."""
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise ValueError("GROQ_API_KEY not found in environment variables.")

    user_model = os.getenv("GROQ_MODEL_NAME")
    if user_model:
        model_name = user_model
    else:
        model_name = GROQ_MODEL_FALLBACK_CHAIN[0]

    if collector:
        collector.add_log(f"✅ Using Groq model: {model_name}")

    # CrewAI v1.9+ uses LiteLLM under the hood.
    # Format: "groq/<model_name>" with the API key passed to the LLM constructor.
    return LLM(
        model=f"groq/{model_name}",
        api_key=api_key,
        temperature=0.1,
    )


def _get_gemini_llm(collector=None):
    """Create a Gemini LLM instance with automatic model fallback."""
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise ValueError("GOOGLE_API_KEY not found in environment variables.")

    user_model = os.getenv("GOOGLE_MODEL_NAME")
    if user_model:
        models_to_try = [user_model]
    else:
        models_to_try = list(GEMINI_MODEL_FALLBACK_CHAIN)

    for model_name in models_to_try:
        if collector:
            collector.add_log(f"🔍 Testing quota for model: {model_name}...")

        if _test_model_quota(api_key, model_name):
            if collector:
                collector.add_log(f"✅ Using model: {model_name}")
            return LLM(
                model=f"gemini/{model_name}",
                api_key=api_key,
                temperature=0.1,
            )
        else:
            if collector:
                collector.add_log(f"⚠️ {model_name}: no quota (limit: 0), trying next...")

    raise ValueError(
        "🚫 ALL Gemini models have zero free-tier quota on this API key. "
        "Fix options:\n"
        "  1. Set LLM_PROVIDER=groq and add a GROQ_API_KEY (free at https://console.groq.com)\n"
        "  2. Enable billing on your Google Cloud project\n"
        "  3. Create a new API key at https://aistudio.google.com/apikey"
    )


def get_llm(collector=None):
    """Create an LLM instance based on the configured provider (Groq or Gemini)."""
    provider = _get_provider()

    if collector:
        collector.add_log(f"🔧 LLM provider: {provider.upper()}")

    if provider == "groq":
        return _get_groq_llm(collector)
    else:
        return _get_gemini_llm(collector)


# ── Error Classification ──────────────────────────────────────────────

def classify_error(error_str: str) -> dict:
    """
    Classify an LLM API error (Gemini or Groq) into actionable categories.
    Returns a dict with 'type', 'message', 'recoverable', and 'retry_after'.
    """
    error_str = str(error_str)

    if "API_KEY_INVALID" in error_str or ("400" in error_str and "API key" in error_str):
        return {
            "type": "invalid_api_key",
            "message": (
                "🔑 INVALID API KEY — Your GOOGLE_API_KEY is invalid or expired. "
                "Generate a new one at https://aistudio.google.com/apikey "
                "and update backend/.env"
            ),
            "recoverable": False,
            "retry_after": None,
        }

    # Detect rate limits from ANY provider (Gemini, Groq, etc.)
    is_rate_limit = (
        "429" in error_str
        or "RESOURCE_EXHAUSTED" in error_str
        or "RateLimitError" in error_str
        or "rate_limit_exceeded" in error_str
        or "Rate limit reached" in error_str
    )

    if is_rate_limit:
        # Distinguish between "limit: 0" (zero quota, non-recoverable) and
        # a genuine temporary rate limit (recoverable with backoff).
        if "limit: 0" in error_str:
            return {
                "type": "zero_quota",
                "message": (
                    "🚫 ZERO QUOTA — This model has limit: 0 on your API key. "
                    "This is NOT a temporary rate limit; retrying won't help.\n"
                    "Fix: Enable billing on your Google Cloud project, or create "
                    "a new API key at https://aistudio.google.com/apikey"
                ),
                "recoverable": False,
                "retry_after": None,
            }

        # Try to extract the suggested wait time from Groq error messages
        # e.g. "Please try again in 2.425s"
        retry_after = 15
        wait_match = re.search(r"try again in ([\d.]+)s", error_str)
        if wait_match:
            retry_after = max(int(float(wait_match.group(1))) + 2, 5)

        return {
            "type": "rate_limited",
            "message": (
                "⏳ Rate limit hit — retrying automatically with backoff. "
                "If this persists, your daily quota may be exhausted."
            ),
            "recoverable": True,
            "retry_after": retry_after,
        }

    if "403" in error_str or "PERMISSION_DENIED" in error_str:
        return {
            "type": "permission_denied",
            "message": (
                "🔒 PERMISSION DENIED — The API key doesn't have access to Gemini. "
                "Make sure the Generative Language API is enabled in your Google Cloud project."
            ),
            "recoverable": False,
            "retry_after": None,
        }

    if "connection" in error_str.lower() or "timeout" in error_str.lower():
        return {
            "type": "network_error",
            "message": "🌐 Network error — Check your internet connection.",
            "recoverable": True,
            "retry_after": 5,
        }

    return {
        "type": "unknown",
        "message": f"❌ Unexpected error: {error_str[:200]}",
        "recoverable": False,
        "retry_after": None,
    }


# ── API Key Validation ────────────────────────────────────────────────

def validate_api_key() -> dict:
    """
    Validate the API key for the active provider (Groq or Gemini).
    """
    import httpx

    provider = _get_provider()

    if provider == "groq":
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            return {
                "valid": False,
                "error": "GROQ_API_KEY not set in environment variables.",
                "error_type": "missing_key",
            }
        if len(api_key) < 10:
            return {
                "valid": False,
                "error": "GROQ_API_KEY appears to be a placeholder.",
                "error_type": "placeholder_key",
            }
        try:
            # Lightweight Groq validation — list models
            resp = httpx.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=10,
            )
            if resp.status_code == 200:
                return {"valid": True, "error": None, "error_type": None}
            elif resp.status_code == 401:
                return {
                    "valid": False,
                    "error": "🔑 Groq API key is invalid. Get one at https://console.groq.com/keys",
                    "error_type": "invalid_api_key",
                }
            else:
                return {
                    "valid": False,
                    "error": f"Groq API check returned status {resp.status_code}",
                    "error_type": "unknown",
                }
        except httpx.ConnectError:
            return {
                "valid": False,
                "error": "🌐 Cannot reach Groq API — check your internet connection.",
                "error_type": "network_error",
            }
        except Exception as e:
            return {
                "valid": False,
                "error": f"Validation failed: {str(e)[:150]}",
                "error_type": "unknown",
            }

    # ── Gemini validation ──
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        return {
            "valid": False,
            "error": "GOOGLE_API_KEY not set in environment variables.",
            "error_type": "missing_key",
        }

    if len(api_key) < 10 or api_key == "your_google_gemini_api_key_here":
        return {
            "valid": False,
            "error": "GOOGLE_API_KEY appears to be a placeholder. Set a real key in backend/.env",
            "error_type": "placeholder_key",
        }

    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
        response = httpx.get(url, timeout=10)

        if response.status_code == 200:
            return {"valid": True, "error": None, "error_type": None}
        elif response.status_code == 400 or response.status_code == 403:
            return {
                "valid": False,
                "error": "🔑 API key is invalid or does not have Gemini access. Check your key.",
                "error_type": "invalid_api_key",
            }
        elif response.status_code == 429:
            return {"valid": True, "error": None, "error_type": None}
        else:
            return {
                "valid": False,
                "error": f"API check returned status {response.status_code}",
                "error_type": "unknown",
            }
    except httpx.ConnectError:
        return {
            "valid": False,
            "error": "🌐 Cannot reach Google API — check your internet connection.",
            "error_type": "network_error",
        }
    except Exception as e:
        return {
            "valid": False,
            "error": f"Validation failed: {str(e)[:150]}",
            "error_type": "unknown",
        }


# ── Self-Imposed Rate Limiter ─────────────────────────────────────────

def check_self_rate_limit():
    """
    Self-imposed rate limiter to prevent hammering the Gemini API.
    Returns (allowed: bool, wait_seconds: float).
    """
    global _request_timestamps
    now = time.time()

    # Clean old timestamps (older than 60 seconds)
    _request_timestamps = [t for t in _request_timestamps if now - t < 60]

    if len(_request_timestamps) >= REQUESTS_PER_MINUTE_LIMIT:
        oldest = _request_timestamps[0]
        wait = 60 - (now - oldest) + 1
        return False, wait

    # Also enforce minimum delay between searches
    if _request_timestamps:
        last = _request_timestamps[-1]
        since_last = now - last
        if since_last < MIN_DELAY_BETWEEN_SEARCHES:
            wait = MIN_DELAY_BETWEEN_SEARCHES - since_last
            time.sleep(wait)  # Brief sleep, don't reject

    _request_timestamps.append(now)
    return True, 0


# ── Retry Logic ───────────────────────────────────────────────────────

def run_crew_with_retry(crew, collector, max_retries=3):
    """
    Run crew.kickoff() with retry for transient rate-limit errors ONLY.
    
    Note: LangChain's ChatGoogleGenerativeAI already has its own max_retries=3
    for transient HTTP errors. This outer retry handles CrewAI-level failures
    (e.g., the whole crew fails due to a rate limit during agent orchestration).
    
    Zero-quota errors (limit: 0) are detected and fail immediately — no retry.
    """
    last_error = None

    for attempt in range(1, max_retries + 1):
        try:
            result = crew.kickoff()
            return result
        except Exception as e:
            error_str = str(e)
            last_error = e
            classified = classify_error(error_str)

            if not classified["recoverable"]:
                # Non-recoverable (zero quota, invalid key, etc.) — fail immediately
                collector.add_log(classified["message"])
                raise

            # Recoverable rate limit — use the parsed retry_after or exponential backoff
            suggested_delay = classified.get("retry_after", BASE_RETRY_DELAY)
            delay = max(suggested_delay, BASE_RETRY_DELAY) * (2 ** (attempt - 1))
            delay = min(delay, 90)  # Cap at 90s
            collector.add_log(
                f"⏳ {classified['message']} (attempt {attempt}/{max_retries}). "
                f"Retrying in {delay}s..."
            )
            logger.warning(f"Rate limited, retrying in {delay}s (attempt {attempt})")
            time.sleep(delay)

    # All retries exhausted
    collector.add_log(f"❌ All {max_retries} retry attempts failed.")
    raise last_error


# ── Tool Instances ─────────────────────────────────────────────────────

search_tool = DuckDuckGoSearchTool()
scraper_tool = WebScraperTool()


# ── Agent Definitions ──────────────────────────────────────────────────

def create_lead_researcher(llm) -> Agent:
    return Agent(
        role="Lead Research Analyst",
        goal="Find the full name of a person given their job title and company via web search.",
        backstory=(
            "Expert OSINT researcher. Expand abbreviations (CEO=Chief Executive Officer, "
            "CMO=Chief Marketing Officer, VP=Vice President, etc). Try 2-3 search queries. "
            "Use Wikipedia, Bloomberg, company sites, news."
        ),
        tools=[search_tool],
        llm=llm,
        verbose=True,
        allow_delegation=False,
        max_iter=3,
    )


def create_forensic_validator(llm) -> Agent:
    return Agent(
        role="Forensic Data Validator",
        goal="Cross-validate the identified person's name in 2+ sources and assign a confidence score 0.0-1.0.",
        backstory=(
            "Meticulous data analyst. Verify names across multiple sources. "
            "Scoring: official/LinkedIn=0.9, Wikipedia/Bloomberg=0.85, major news=0.75, "
            "blogs=0.6, forums=0.4. Average top 2 sources, +0.1 if 3+ agree. Cap at 1.0."
        ),
        tools=[search_tool],
        llm=llm,
        verbose=True,
        allow_delegation=False,
        max_iter=2,
    )


def create_data_reporter(llm) -> Agent:
    return Agent(
        role="Data Report Specialist",
        goal="Format validated findings into a strict JSON object. Output ONLY valid JSON.",
        backstory=(
            "Data formatting specialist. Output clean JSON. Handle name prefixes (Dr., Mr.), "
            "middle names, compound last names. Use 'Not Found' if person wasn't found."
        ),
        tools=[],
        llm=llm,
        verbose=True,
        allow_delegation=False,
        max_iter=1,
    )


# ── Task Definitions ──────────────────────────────────────────────────

def create_research_task(agent: Agent, title: str, company: str) -> Task:
    return Task(
        description=(
            f"Find the full name of the '{title}' at '{company}'.\n"
            f"1. Expand abbreviations (CEO→Chief Executive Officer, etc)\n"
            f"2. Search 2-3 queries like '{company} {title} name', 'who is {title} of {company}'\n"
            f"3. Report candidate names with source URLs and your best guess."
        ),
        expected_output="Candidate names with source URLs and the most likely correct full name.",
        agent=agent,
    )


def create_validation_task(agent: Agent, title: str, company: str, research_context: str = "") -> Task:
    return Task(
        description=(
            f"Validate the person identified as '{title}' at '{company}'.\n"
            f"Research findings:\n{research_context}\n\n"
            f"1. Verify the name in 2+ independent sources via search\n"
            f"2. Assign confidence 0.0-1.0 based on source quality\n"
            f"3. Select the best source URL."
        ),
        expected_output="Confirmed full name (or 'Not Found'), confidence score, and best source URL.",
        agent=agent,
    )


def create_reporting_task(agent: Agent, title: str, company: str, validation_context: str = "") -> Task:
    return Task(
        description=(
            f"Format results for '{title}' at '{company}' as JSON.\n"
            f"Validation findings:\n{validation_context}\n\n"
            f'Output ONLY this JSON:\n'
            f'{{"first_name":"...","last_name":"...","title":"{title}",'
            f'"company":"{company}","source_url":"...","confidence_score":0.0}}\n'
            f"Use 'Not Found' and 0.0 if person wasn't found. No markdown fences."
        ),
        expected_output=(
            '{"first_name":"...","last_name":"...","title":"...","company":"...","source_url":"...","confidence_score":0.0}'
        ),
        agent=agent,
    )


# ── Crew Execution ─────────────────────────────────────────────────────

class LogCollector:
    """Collects verbose output from CrewAI for streaming to the frontend."""

    def __init__(self):
        self.logs: list[str] = []
        self._callbacks: list[Callable] = []

    def add_callback(self, callback: Callable):
        self._callbacks.append(callback)

    def add_log(self, message: str):
        self.logs.append(message)
        for cb in self._callbacks:
            try:
                cb(message)
            except Exception:
                pass

    def get_logs(self) -> list[str]:
        return list(self.logs)


# Global log storage: task_id -> LogCollector
_log_collectors: dict[str, LogCollector] = {}


def get_log_collector(task_id: str) -> LogCollector:
    """Get or create a log collector for a task."""
    if task_id not in _log_collectors:
        _log_collectors[task_id] = LogCollector()
    return _log_collectors[task_id]


def cleanup_log_collector(task_id: str):
    """Remove a log collector after streaming is done."""
    _log_collectors.pop(task_id, None)


def run_person_search(
    title: str,
    company: str,
    task_id: str = "default",
) -> dict:
    """
    Run the full CrewAI pipeline to find a person by title and company.
    
    Returns a normalized result dict.
    """
    collector = get_log_collector(task_id)
    collector.add_log(f"🚀 Starting search: '{title}' at '{company}'")

    # ── Pre-flight: validate API key ───────────────────────────────
    collector.add_log("🔑 Validating API key...")
    key_check = validate_api_key()
    if not key_check["valid"]:
        error_msg = key_check["error"]
        collector.add_log(f"❌ {error_msg}")
        return {
            "first_name": "Error",
            "last_name": "Error",
            "title": title,
            "company": company,
            "source_url": "",
            "confidence_score": 0.0,
            "status": "error",
            "error": error_msg,
            "error_type": key_check.get("error_type", "unknown"),
        }
    collector.add_log("✅ API key validated successfully")

    # ── Pre-flight: self-imposed rate limit check ─────────────────
    allowed, wait_time = check_self_rate_limit()
    if not allowed:
        collector.add_log(
            f"⏳ Rate limit: too many requests. Waiting {wait_time:.0f}s before starting..."
        )
        time.sleep(wait_time)
        collector.add_log("✅ Rate limit cleared, proceeding...")

    # ── Initialize LLM ────────────────────────────────────────────
    try:
        llm = get_llm(collector=collector)
        collector.add_log("✅ LLM initialized successfully")
    except Exception as e:
        error_msg = str(e)
        classified = classify_error(error_msg)
        # Use the ValueError message directly if it's our own descriptive error
        display_msg = error_msg if "ZERO QUOTA" in error_msg or "ALL Gemini models" in error_msg else classified["message"]
        collector.add_log(f"❌ LLM initialization failed: {display_msg}")
        return {
            "first_name": "Error",
            "last_name": "Error",
            "title": title,
            "company": company,
            "source_url": "",
            "confidence_score": 0.0,
            "status": "error",
            "error": display_msg,
            "error_type": classified["type"],
        }

    # Create agents
    researcher = create_lead_researcher(llm)
    validator = create_forensic_validator(llm)
    reporter = create_data_reporter(llm)
    collector.add_log("🤖 Agents created: Lead Researcher, Forensic Validator, Data Reporter")

    try:
        # Redirect CrewAI verbose output to our collector
        import io
        import sys

        class OutputCapture:
            def __init__(self, collector, original):
                self.collector = collector
                self.original = original
                self.buffer = ""

            def write(self, text):
                self.original.write(text)
                self.buffer += text
                while "\n" in self.buffer:
                    line, self.buffer = self.buffer.split("\n", 1)
                    line = line.strip()
                    if line:
                        self.collector.add_log(line)

            def flush(self):
                self.original.flush()
                if self.buffer.strip():
                    self.collector.add_log(self.buffer.strip())
                    self.buffer = ""

        old_stdout = sys.stdout
        sys.stdout = OutputCapture(collector, old_stdout)

        try:
            # ── PHASE 1: Research ──────────────────────────────────
            collector.add_log("═" * 50)
            collector.add_log("🔍 PHASE 1: Lead Researcher starting search...")
            collector.add_log("═" * 50)

            research_task = create_research_task(researcher, title, company)
            research_crew = Crew(
                agents=[researcher],
                tasks=[research_task],
                process=Process.sequential,
                verbose=True,
            )
            research_result = run_crew_with_retry(research_crew, collector)
            research_output = str(research_result)[:1500]
            collector.add_log(f"📝 Research findings collected ({len(research_output)} chars)")

            # Wait for Groq TPM window to reset between phases
            collector.add_log(f"⏳ Waiting {INTER_PHASE_DELAY}s for rate limit window to reset...")
            time.sleep(INTER_PHASE_DELAY)

            # ── PHASE 2: Validation ────────────────────────────────
            collector.add_log("═" * 50)
            collector.add_log("🔍 PHASE 2: Forensic Validator checking findings...")
            collector.add_log("═" * 50)

            validation_task = create_validation_task(validator, title, company, research_output)
            validation_crew = Crew(
                agents=[validator],
                tasks=[validation_task],
                process=Process.sequential,
                verbose=True,
            )
            validation_result = run_crew_with_retry(validation_crew, collector)
            validation_output = str(validation_result)[:1000]
            collector.add_log(f"📝 Validation complete ({len(validation_output)} chars)")

            # Wait for Groq TPM window to reset between phases
            collector.add_log(f"⏳ Waiting {INTER_PHASE_DELAY}s for rate limit window to reset...")
            time.sleep(INTER_PHASE_DELAY)

            # ── PHASE 3: Reporting ─────────────────────────────────
            collector.add_log("═" * 50)
            collector.add_log("📊 PHASE 3: Data Reporter formatting output...")
            collector.add_log("═" * 50)

            reporting_task = create_reporting_task(reporter, title, company, validation_output)
            reporting_crew = Crew(
                agents=[reporter],
                tasks=[reporting_task],
                process=Process.sequential,
                verbose=True,
            )
            result = run_crew_with_retry(reporting_crew, collector)

        finally:
            sys.stdout = old_stdout

        collector.add_log("═" * 50)
        collector.add_log("📊 Processing final output...")
        collector.add_log("═" * 50)

        # Parse the result
        raw_output = str(result)
        collector.add_log(f"Raw output: {raw_output[:200]}...")

        parsed = parse_crew_output(raw_output)

        if parsed:
            normalized = normalize_result(parsed, title, company)
            collector.add_log(
                f"✅ Result: {normalized['first_name']} {normalized['last_name']} "
                f"(confidence: {normalized['confidence_score']})"
            )
            return normalized
        else:
            collector.add_log("⚠️ Could not parse structured output, attempting fallback...")
            # Fallback: try to extract name from raw text
            return {
                "first_name": "Not Found",
                "last_name": "Not Found",
                "title": title,
                "company": company,
                "source_url": "",
                "confidence_score": 0.0,
                "status": "not_found",
            }

    except Exception as e:
        error_msg = str(e)
        classified = classify_error(error_msg)
        collector.add_log(f"❌ Pipeline error: {classified['message']}")

        if classified["type"] in ("rate_limited", "zero_quota"):
            collector.add_log(
                "💡 TIP: If retries keep failing, your quota may be zero or exhausted. "
                "Try: (1) Enable billing on your Google Cloud project, "
                "(2) Create a new API key at https://aistudio.google.com/apikey, or "
                "(3) Wait ~24h for quota provisioning on new projects."
            )
        elif classified["type"] == "invalid_api_key":
            collector.add_log(
                "💡 TIP: Go to https://aistudio.google.com/apikey → Create API Key → "
                "copy the key → paste into backend/.env → restart the server."
            )

        return {
            "first_name": "Error",
            "last_name": "Error",
            "title": title,
            "company": company,
            "source_url": "",
            "confidence_score": 0.0,
            "status": "error",
            "error": classified["message"],
            "error_type": classified["type"],
        }
    finally:
        collector.add_log("🏁 Search complete.")
