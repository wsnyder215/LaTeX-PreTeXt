"""API tools for fetching paper metadata and full text.

This module provides functions to interact with academic APIs:
- Semantic Scholar: Primary metadata source, provides published DOIs
- CrossRef: DOI metadata (fallback)
- arXiv: arXiv paper metadata (fallback)
- Unpaywall: Open access full text links
- PDF extraction: Extract text from PDF URLs

Design principle: Prefer deterministic API data over LLM extraction.
"""

from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET

import requests

# API endpoints
SEMANTIC_SCHOLAR_API = "https://api.semanticscholar.org/graph/v1/paper"
CROSSREF_API = "https://api.crossref.org/works"
ARXIV_API = "http://export.arxiv.org/api/query"
UNPAYWALL_API = "https://api.unpaywall.org/v2"

# Request timeout in seconds
REQUEST_TIMEOUT = 30

# Retry configuration for rate limits
MAX_RETRIES = 3
INITIAL_BACKOFF = 1.0  # seconds
BACKOFF_MULTIPLIER = 2.0

# User agent for API requests (required by some APIs)
USER_AGENT = "PaperAnalyzer/1.0 (Educational Tool; mailto:student@university.edu)"


def _request_with_retry(
    method: str,
    url: str,
    max_retries: int = MAX_RETRIES,
    **kwargs,
) -> requests.Response | None:
    """Make an HTTP request with retry logic for rate limits.

    Retries on 429 (Too Many Requests) with exponential backoff.

    Args:
        method: HTTP method ("get" or "post")
        url: Request URL
        max_retries: Maximum number of retry attempts
        **kwargs: Additional arguments passed to requests

    Returns:
        Response object or None if all retries failed
    """
    kwargs.setdefault("timeout", REQUEST_TIMEOUT)
    kwargs.setdefault("headers", {})
    kwargs["headers"].setdefault("User-Agent", USER_AGENT)

    backoff = INITIAL_BACKOFF

    for attempt in range(max_retries + 1):
        try:
            response = requests.request(method, url, **kwargs)

            if response.status_code == 429:
                if attempt < max_retries:
                    # Check for Retry-After header
                    retry_after = response.headers.get("Retry-After")
                    if retry_after:
                        try:
                            wait_time = float(retry_after)
                        except ValueError:
                            wait_time = backoff
                    else:
                        wait_time = backoff

                    time.sleep(wait_time)
                    backoff *= BACKOFF_MULTIPLIER
                    continue
                else:
                    return None  # All retries exhausted

            return response

        except requests.RequestException:
            if attempt < max_retries:
                time.sleep(backoff)
                backoff *= BACKOFF_MULTIPLIER
                continue
            return None

    return None


def extract_arxiv_id(url: str) -> str | None:
    """Extract arXiv ID from various URL formats.

    Supports:
    - https://arxiv.org/abs/1706.03762
    - https://arxiv.org/pdf/1706.03762.pdf
    - http://arxiv.org/abs/1706.03762v3
    - arxiv:1706.03762
    - 1706.03762 (bare ID)

    Args:
        url: URL or identifier string

    Returns:
        Normalized arXiv ID (e.g., "1706.03762") or None if not found
    """
    # Pattern for arXiv IDs: YYMM.NNNNN or older format like hep-th/9901001
    new_format = r"(\d{4}\.\d{4,5})(v\d+)?"
    old_format = r"([a-z-]+/\d{7})(v\d+)?"

    # Try new format first
    match = re.search(new_format, url)
    if match:
        return match.group(1)

    # Try old format
    match = re.search(old_format, url)
    if match:
        return match.group(1)

    return None


def extract_doi(url: str) -> str | None:
    """Extract DOI from various URL formats.

    Supports:
    - https://doi.org/10.1234/example
    - http://dx.doi.org/10.1234/example
    - doi:10.1234/example
    - 10.1234/example (bare DOI)

    Args:
        url: URL or identifier string

    Returns:
        Normalized DOI (e.g., "10.1234/example") or None if not found
    """
    # DOI pattern: 10.XXXX/anything
    pattern = r"(10\.\d{4,}/[^\s]+)"

    match = re.search(pattern, url)
    if match:
        # Clean up trailing punctuation that might have been captured
        doi = match.group(1).rstrip(".,;:)")
        return doi

    return None


def fetch_semantic_scholar(identifier: str, id_type: str = "arxiv", api_key: str | None = None) -> dict | None:
    """Fetch paper metadata from Semantic Scholar API.

    Semantic Scholar is the primary metadata source. It provides:
    - Title, authors, year, abstract
    - Venue information
    - Published DOI (arXiv papers often get published elsewhere)
    - External IDs (arXiv, DOI, etc.)

    Args:
        identifier: arXiv ID or DOI
        id_type: "arxiv" or "doi"
        api_key: Optional API key for higher rate limits.
                 If not provided, reads from SEMANTIC_SCHOLAR_API_KEY env var.

    Returns:
        Dict with metadata or None if not found
    """
    import os
    if api_key is None:
        api_key = os.getenv("SEMANTIC_SCHOLAR_API_KEY", "").strip() or None

    # Build paper ID for Semantic Scholar
    if id_type == "arxiv":
        paper_id = f"arXiv:{identifier}"
    else:
        paper_id = identifier

    # Fields to request
    fields = "title,authors,year,abstract,venue,externalIds,openAccessPdf"

    # Build headers (API key enables higher rate limits)
    headers = {}
    if api_key:
        headers["x-api-key"] = api_key

    response = _request_with_retry(
        "get",
        f"{SEMANTIC_SCHOLAR_API}/{paper_id}",
        params={"fields": fields},
        headers=headers,
    )

    if response is None:
        return None

    if response.status_code == 200:
        data = response.json()
        return {
            "title": data.get("title"),
            "authors": [a.get("name") for a in data.get("authors", [])],
            "year": data.get("year"),
            "abstract": data.get("abstract"),
            "venue": data.get("venue"),
            "external_ids": data.get("externalIds", {}),
            "open_access_pdf": data.get("openAccessPdf"),
        }
    elif response.status_code == 404:
        return None
    else:
        return None


def fetch_crossref(doi: str, email: str | None = None) -> dict | None:
    """Fetch paper metadata from CrossRef API.

    CrossRef is a fallback for DOI metadata when Semantic Scholar fails.
    It provides:
    - Title, authors, publication date
    - Container (journal/conference) information
    - Links to full text

    Providing an email puts you in CrossRef's "polite pool" for better rate limits.

    Args:
        doi: DOI string (e.g., "10.1234/example")
        email: Email for API identification (polite pool).
               If not provided, reads from API_EMAIL env var.

    Returns:
        Dict with metadata or None if not found
    """
    import os
    if email is None:
        email = os.getenv("API_EMAIL", "student@example.edu")

    response = _request_with_retry(
        "get",
        f"{CROSSREF_API}/{doi}",
        params={"mailto": email},
    )

    if response is None or response.status_code != 200:
        return None

    data = response.json()
    message = data.get("message", {})

    # Extract authors
    authors = []
    for author in message.get("author", []):
        name_parts = []
        if author.get("given"):
            name_parts.append(author["given"])
        if author.get("family"):
            name_parts.append(author["family"])
        if name_parts:
            authors.append(" ".join(name_parts))

    # Extract year from published date
    year = None
    date_parts = message.get("published", {}).get("date-parts", [[]])
    if date_parts and date_parts[0]:
        year = date_parts[0][0]

    # Extract venue
    venue = None
    container = message.get("container-title", [])
    if container:
        venue = container[0]

    return {
        "title": message.get("title", [None])[0],
        "authors": authors,
        "year": year,
        "abstract": message.get("abstract"),
        "venue": venue,
    }


def fetch_arxiv(arxiv_id: str) -> dict | None:
    """Fetch paper metadata from arXiv API.

    arXiv API is a fallback for arXiv papers when Semantic Scholar fails.
    It provides:
    - Title, authors, abstract
    - Submission date
    - PDF link

    Args:
        arxiv_id: arXiv ID (e.g., "1706.03762")

    Returns:
        Dict with metadata or None if not found
    """
    response = _request_with_retry(
        "get",
        ARXIV_API,
        params={"id_list": arxiv_id, "max_results": 1},
    )

    if response is None or response.status_code != 200:
        return None

    try:
        # Parse XML response
        root = ET.fromstring(response.content)
    except ET.ParseError:
        return None

    # Define namespaces
    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "arxiv": "http://arxiv.org/schemas/atom",
    }

    # Find entry
    entry = root.find("atom:entry", ns)
    if entry is None:
        return None

    # Check if we got a valid entry (not an error)
    title_elem = entry.find("atom:title", ns)
    if title_elem is None:
        return None

    title = title_elem.text
    if title:
        # Clean up title (remove newlines, extra spaces)
        title = " ".join(title.split())

    # Extract authors
    authors = []
    for author in entry.findall("atom:author", ns):
        name = author.find("atom:name", ns)
        if name is not None and name.text:
            authors.append(name.text)

    # Extract abstract
    summary = entry.find("atom:summary", ns)
    abstract = None
    if summary is not None and summary.text:
        abstract = " ".join(summary.text.split())

    # Extract year from published date
    published = entry.find("atom:published", ns)
    year = None
    if published is not None and published.text:
        year = int(published.text[:4])

    # Extract PDF link
    pdf_link = None
    for link in entry.findall("atom:link", ns):
        if link.get("title") == "pdf":
            pdf_link = link.get("href")
            break

    return {
        "title": title,
        "authors": authors,
        "year": year,
        "abstract": abstract,
        "venue": "arXiv",
        "pdf_link": pdf_link,
    }


def fetch_unpaywall(doi: str, email: str | None = None) -> dict | None:
    """Fetch open access information from Unpaywall API.

    Unpaywall finds legally free versions of papers. It provides:
    - Best open access location (URL to free PDF)
    - License information
    - Version information (published, accepted, submitted)

    Args:
        doi: DOI string
        email: Email for API identification (required by Unpaywall).
               If not provided, reads from UNPAYWALL_EMAIL env var.

    Returns:
        Dict with OA information or None if not found
    """
    import os
    if email is None:
        email = os.getenv("API_EMAIL", "student@example.edu")

    response = _request_with_retry(
        "get",
        f"{UNPAYWALL_API}/{doi}",
        params={"email": email},
    )

    if response is None or response.status_code != 200:
        return None

    data = response.json()

    # Get best OA location
    best_oa = data.get("best_oa_location")
    if best_oa:
        return {
            "is_oa": data.get("is_oa", False),
            "oa_url": best_oa.get("url_for_pdf") or best_oa.get("url"),
            "oa_version": best_oa.get("version"),
            "license": best_oa.get("license"),
        }
    else:
        return {
            "is_oa": False,
            "oa_url": None,
            "oa_version": None,
            "license": None,
        }


def extract_pdf_text(pdf_url: str, max_pages: int = 20) -> str | None:
    """Extract text content from a PDF URL.

    Uses PyMuPDF (fitz) for PDF parsing. Limits extraction to first
    N pages to avoid processing very long papers.

    Args:
        pdf_url: URL to PDF file
        max_pages: Maximum number of pages to extract

    Returns:
        Extracted text or None if extraction fails
    """
    try:
        import fitz  # PyMuPDF
    except ImportError:
        # PyMuPDF not installed
        return None

    # Download PDF with retry (PDFs can be large, use longer timeout)
    response = _request_with_retry("get", pdf_url, timeout=60)

    if response is None or response.status_code != 200:
        return None

    try:
        # Open PDF from bytes
        doc = fitz.open(stream=response.content, filetype="pdf")

        # Extract text from pages
        text_parts = []
        for page_num in range(min(len(doc), max_pages)):
            page = doc[page_num]
            text = page.get_text()
            if text:
                text_parts.append(text)

        doc.close()

        if text_parts:
            return "\n\n".join(text_parts)
        else:
            return None

    except Exception:
        # PDF parsing can fail in many ways
        return None


def get_arxiv_pdf_url(arxiv_id: str) -> str:
    """Get direct PDF URL for an arXiv paper.

    Args:
        arxiv_id: arXiv ID (e.g., "1706.03762")

    Returns:
        PDF URL
    """
    return f"https://arxiv.org/pdf/{arxiv_id}.pdf"


def get_arxiv_abs_url(arxiv_id: str) -> str:
    """Get abstract page URL for an arXiv paper.

    Args:
        arxiv_id: arXiv ID (e.g., "1706.03762")

    Returns:
        Abstract page URL
    """
    return f"https://arxiv.org/abs/{arxiv_id}"


def get_doi_url(doi: str) -> str:
    """Get DOI resolver URL.

    Args:
        doi: DOI string

    Returns:
        DOI resolver URL
    """
    return f"https://doi.org/{doi}"
