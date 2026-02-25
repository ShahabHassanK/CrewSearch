"""
tools.py — Custom tools for CrewAI agents.
DuckDuckGo search and web scraping utilities.
"""

import httpx
from bs4 import BeautifulSoup
from crewai.tools import BaseTool
from ddgs import DDGS
from pydantic import Field
from typing import Type
from pydantic import BaseModel


# ── DuckDuckGo Search Tool ─────────────────────────────────────────────

class DuckDuckGoSearchInput(BaseModel):
    query: str = Field(..., description="The search query to look up on DuckDuckGo.")


class DuckDuckGoSearchTool(BaseTool):
    name: str = "DuckDuckGo Search"
    description: str = (
        "Search the web using DuckDuckGo. Returns titles, snippets, and URLs. "
        "Use this to find information about people, companies, and their roles. "
        "Input should be a search query string."
    )
    args_schema: Type[BaseModel] = DuckDuckGoSearchInput

    def _run(self, query: str) -> str:
        try:
            ddgs = DDGS()
            results = list(ddgs.text(query, max_results=5))

            if not results:
                return f"No results found for: {query}"

            output_lines = []
            for i, r in enumerate(results, 1):
                title = r.get("title", "No title")
                snippet = r.get("body", "No snippet")[:200]
                url = r.get("href", "No URL")
                output_lines.append(f"{i}. {title} | {snippet} | {url}")
            return "\n".join(output_lines)

        except Exception as e:
            return f"Search error for '{query}': {str(e)}"


# ── Web Scraper Tool ───────────────────────────────────────────────────

class WebScraperInput(BaseModel):
    url: str = Field(..., description="The URL of the web page to scrape for deeper information.")


class WebScraperTool(BaseTool):
    name: str = "Web Page Scraper"
    description: str = (
        "Scrape a web page to extract its text content. "
        "Use this when search snippets are insufficient and you need "
        "to read the full page for a person's name. Input should be a URL."
    )
    args_schema: Type[BaseModel] = WebScraperInput

    def _run(self, url: str) -> str:
        try:
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                )
            }
            with httpx.Client(timeout=15, follow_redirects=True) as client:
                response = client.get(url, headers=headers)
                response.raise_for_status()

            soup = BeautifulSoup(response.text, "html.parser")

            # Remove script and style elements
            for tag in soup(["script", "style", "nav", "footer", "header"]):
                tag.decompose()

            text = soup.get_text(separator="\n", strip=True)

            # Truncate to stay within Groq TPM limits
            if len(text) > 1500:
                text = text[:1500] + "\n[truncated]"

            return f"Content from {url}:\n{text}"

        except Exception as e:
            return f"Failed to scrape {url}: {str(e)}"
