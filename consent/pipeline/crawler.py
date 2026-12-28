import sys
import asyncio

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

import logging
import time
from urllib.parse import urlparse, urljoin, urldefrag

from playwright.sync_api import sync_playwright

from .link_fitter import is_policy_link


logger = logging.getLogger(__name__)

MAX_PAGES = 200
MAX_DEPTH = 2
MAX_TOTAL_TIME = 180  # 3 minutes


SKIP_EXTENSIONS = (
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".svg",
    ".ico",
    ".css",
    ".js",
    ".zip",
    ".rar",
    ".mp4",
    ".mp3",
    ".avi",
    ".mov",
)


CRAWL_KEYWORDS = [
    "contact",
    "signup",
    "sign-up",
    "register",
    "login",
    "apply",
    "form",
    "enquiry",
    "inquiry",
    "account",
    "profile",
    "checkout",
    "booking",
]


def normalize_start_url(url):
    if not url:
        return url

    url = url.strip()

    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    return normalize_url(url)


def normalize_domain(domain):
    domain = domain.lower()

    if domain.startswith("www."):
        domain = domain[4:]

    return domain


def normalize_url(url):
    if not url:
        return None

    url = url.strip()

    if not url:
        return None

    url, _fragment = urldefrag(url)

    parsed = urlparse(url)

    if parsed.scheme not in ["http", "https"]:
        return None

    if url.lower().endswith(SKIP_EXTENSIONS):
        return None

    # remove trailing slash except root URL
    if len(url) > len(f"{parsed.scheme}://{parsed.netloc}/"):
        url = url.rstrip("/")

    return url


def is_same_site(start_url, link):
    start_domain = normalize_domain(urlparse(start_url).netloc)
    link_domain = normalize_domain(urlparse(link).netloc)

    return start_domain == link_domain


def should_crawl_link(start_url, link, depth):
    if not link:
        return False

    parsed = urlparse(link)

    if parsed.scheme not in ["http", "https"]:
        return False

    if not is_same_site(start_url, link):
        return False

    lowered = link.lower()

    if any(lowered.endswith(ext) for ext in SKIP_EXTENSIONS):
        return False

    if any(bad in lowered for bad in ["logout", "signout", "delete"]):
        return False

    # Always allow first level internal pages
    if depth <= 0:
        return True

    # For deeper pages, prefer consent-relevant pages
    return any(keyword in lowered for keyword in CRAWL_KEYWORDS)


def safe_visit(page, url, depth):
    try:
        print(f"[CRAWLER] Visiting depth={depth}: {url}", flush=True)
        logger.info(f"[DEPTH {depth}] Visiting: {url}")

        page.goto(
            url,
            timeout=25000,
            wait_until="domcontentloaded",
        )

        try:
            page.wait_for_selector(
                "input, textarea, select, form",
                timeout=5000,
            )
        except Exception:
            page.wait_for_timeout(1000)

        return page.content()

    except Exception as first_error:
        logger.warning(
            f"Primary load failed: {url} | {first_error}"
        )

        try:
            page.goto(
                url,
                timeout=15000,
                wait_until="load",
            )
            return page.content()

        except Exception as second_error:
            logger.warning(
                f"Fallback load failed: {url} | {second_error}"
            )
            return None


def extract_links_from_page(page, current_url):
    try:
        raw_links = page.eval_on_selector_all(
            "a",
            "els => els.map(e => e.getAttribute('href'))",
        )

        links = []

        for href in raw_links:
            if not href:
                continue

            absolute = urljoin(current_url, href)
            normalized = normalize_url(absolute)

            if normalized:
                links.append(normalized)

        return links

    except Exception as exc:
        logger.warning(f"Link extraction failed on {current_url}: {exc}")
        return []


def page_has_form(html):
    if not html:
        return False

    lowered = html.lower()

    return any(
        tag in lowered
        for tag in [
            "<form",
            "<input",
            "<textarea",
            "<select",
        ]
    )


def crawl_website(start_url):
    start_url = normalize_start_url(start_url)

    policy_url = None
    visited = set()
    queued = set([start_url])
    to_visit = [(start_url, 0)]
    pages = []

    start_time = time.time()

    print(f"[CRAWLER] Starting crawl: {start_url}", flush=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ],
        )

        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            ignore_https_errors=True,
        )

        page = context.new_page()

        try:
            while to_visit and len(visited) < MAX_PAGES:
                if time.time() - start_time > MAX_TOTAL_TIME:
                    print("[CRAWLER] Stopped: max crawl time reached", flush=True)
                    break

                url, depth = to_visit.pop(0)

                if depth > MAX_DEPTH:
                    continue

                if url in visited:
                    continue

                html = safe_visit(page, url, depth)
                visited.add(url)

                if not html:
                    continue

                links = extract_links_from_page(page, url)

                for link in links[:50]:
                    if policy_url is None and is_policy_link(link):
                        policy_url = link

                    if not should_crawl_link(start_url, link, depth):
                        continue

                    if link in visited or link in queued:
                        continue

                    queued.add(link)
                    to_visit.append((link, depth + 1))

                if page_has_form(html):
                    pages.append(
                        {
                            "url": url,
                            "depth": depth,
                            "html": html,
                        }
                    )

                    print(f"[CRAWLER] Form page found: {url}", flush=True)

        finally:
            browser.close()

    print(
        f"[CRAWLER] Finished. pages_crawled={len(visited)}, "
        f"form_pages_found={len(pages)}, policy_url={policy_url}",
        flush=True,
    )

    return {
        "pages": pages,
        "policy_url": policy_url,
        "pages_crawled": len(visited),
        "form_pages_found": len(pages),
    }