import time
import requests

from bs4 import BeautifulSoup

from urllib.parse import (
    urljoin,
    urlparse,
    urlunparse,
    parse_qsl,
    urlencode
)

from urllib.robotparser import RobotFileParser

from requests.exceptions import (
    Timeout,
    ConnectionError,
    RequestException
)

from scanner.services.web.web import (
    DEFAULT_HEADERS
)

try:

    from playwright.sync_api import (
        sync_playwright,
        TimeoutError as PlaywrightTimeoutError,
        Error as PlaywrightError
    )

except Exception:

    sync_playwright = None
    PlaywrightTimeoutError = Exception
    PlaywrightError = Exception


MAX_PAGES = 1000
MAX_DEPTH = 5
REQUEST_TIMEOUT = 8
PLAYWRIGHT_TIMEOUT_MS = REQUEST_TIMEOUT * 1000
MAX_BODY_BYTES = 2 * 1024 * 1024


PRIORITY_TERMS = [
    "contact",
    "login",
    "register",
    "signup",
    "sign-up",
    "account",
    "profile",
    "checkout",
    "payment",
    "booking",
    "appointment",
    "privacy",
    "careers",
    "support",
    "subscribe"
]


RISKY_TERMS = [
    "logout",
    "delete",
    "remove",
    "cancel",
    "unsubscribe",
    "signout",
    "sign-out"
]


STATIC_EXTENSIONS = (
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".svg",
    ".webp",
    ".ico",
    ".css",
    ".js",
    ".pdf",
    ".zip",
    ".rar",
    ".7z",
    ".mp3",
    ".mp4",
    ".avi",
    ".mov",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot"
)


PERSONAL_DATA_FIELDS = {
    "name": [
        "name",
        "full name",
        "first name",
        "last name"
    ],
    "email": [
        "email",
        "e-mail"
    ],
    "phone": [
        "phone",
        "mobile",
        "contact number",
        "telephone"
    ],
    "address": [
        "address",
        "city",
        "state",
        "pincode",
        "postal code",
        "zip"
    ],
    "date_of_birth": [
        "date of birth",
        "dob",
        "birth date"
    ],
    "identity": [
        "aadhaar",
        "aadhar",
        "pan",
        "passport",
        "government id",
        "identity",
        "id"
    ],
    "account": [
        "username",
        "user id",
        "password",
        "login"
    ],
    "financial": [
        "card",
        "bank",
        "payment",
        "upi",
        "invoice"
    ],
    "employment": [
        "resume",
        "cv",
        "salary",
        "employee"
    ],
    "health": [
        "medical",
        "health",
        "diagnosis",
        "insurance"
    ]
}


PROCESSING_KEYWORDS = [
    "personal data",
    "personal information",
    "we collect",
    "we process",
    "privacy policy",
    "privacy notice",
    "register",
    "sign up",
    "login",
    "contact us",
    "checkout",
    "payment",
    "profile",
    "account",
    "subscribe",
    "newsletter",
    "booking",
    "appointment"
]


def normalize_url(url):

    parsed = urlparse(url)

    if not parsed.scheme:

        parsed = urlparse(
            f"https://{url}"
        )

    query = [
        (key, value)
        for key, value in parse_qsl(
            parsed.query,
            keep_blank_values=True
        )
        if not key.lower().startswith("utm_")
    ]

    path = parsed.path or "/"

    return urlunparse((
        parsed.scheme.lower(),
        parsed.netloc.lower(),
        path.rstrip("/") or "/",
        "",
        urlencode(query),
        ""
    ))


def same_domain(url, base_domain):

    return (
        urlparse(url).netloc.lower()
        == base_domain
    )


def should_skip_url(url):

    path = urlparse(url).path.lower()

    if path.endswith(STATIC_EXTENSIONS):

        return True

    return any(
        term in path
        for term in RISKY_TERMS
    )


def priority_score(url):

    lowered = url.lower()

    for index, term in enumerate(PRIORITY_TERMS):

        if term in lowered:

            return index

    return len(PRIORITY_TERMS)


def add_unique(items, value):

    if value not in items:

        items.append(value)


def load_robots(base_url):

    parsed = urlparse(base_url)

    robots_url = urlunparse((
        parsed.scheme,
        parsed.netloc,
        "/robots.txt",
        "",
        "",
        ""
    ))

    parser = RobotFileParser()

    parser.set_url(
        robots_url
    )

    try:

        parser.read()

    except Exception:

        return None

    return parser


def fetch_page_with_requests(url):

    response = requests.get(
        url,
        timeout=REQUEST_TIMEOUT,
        allow_redirects=True,
        headers=DEFAULT_HEADERS,
        stream=True
    )

    content_type = response.headers.get(
        "Content-Type",
        ""
    ).lower()

    if "text/html" not in content_type:

        final_url = response.url

        status_code = response.status_code

        response.close()

        return final_url, status_code, ""

    content = response.raw.read(
        MAX_BODY_BYTES,
        decode_content=True
    )

    response.close()

    return (
        response.url,
        response.status_code,
        content.decode(
            response.encoding or "utf-8",
            errors="ignore"
        )
    )


def fetch_page_with_playwright(page, url):

    response = page.goto(
        url,
        wait_until="domcontentloaded",
        timeout=PLAYWRIGHT_TIMEOUT_MS
    )

    page.wait_for_timeout(
        500
    )

    final_url = page.url

    status_code = (
        response.status
        if response
        else None
    )

    content_type = ""

    if response:

        content_type = response.headers.get(
            "content-type",
            ""
        ).lower()

    if content_type and "text/html" not in content_type:

        return final_url, status_code, ""

    html = page.content()

    if len(html.encode("utf-8")) > MAX_BODY_BYTES:

        html = html[:MAX_BODY_BYTES]

    return final_url, status_code, html


def first_visible_locator(page, selectors):

    for selector in selectors:

        locator = page.locator(
            selector
        ).first

        try:

            if locator.count() and locator.is_visible():

                return locator

        except Exception:

            continue

    return None


def perform_login(page, auth_options, start_url):

    if not isinstance(auth_options, dict):

        return False, False, "Auth options are invalid", None

    if not auth_options.get("enabled"):

        return False, False, None, None

    username = auth_options.get("username")

    password = auth_options.get("password")

    if not username or not password:

        return True, False, "Username or password not provided", None

    login_url = auth_options.get(
        "login_url"
    ) or start_url

    username_selector = auth_options.get(
        "username_selector"
    )

    password_selector = auth_options.get(
        "password_selector"
    )

    submit_selector = auth_options.get(
        "submit_selector"
    )

    page.goto(
        login_url,
        wait_until="domcontentloaded",
        timeout=PLAYWRIGHT_TIMEOUT_MS
    )

    page.wait_for_timeout(
        500
    )

    username_locators = [
        username_selector,
        "input[type='email']",
        "input[name*='email' i]",
        "input[id*='email' i]",
        "input[name*='user' i]",
        "input[id*='user' i]",
        "input[name*='login' i]",
        "input[id*='login' i]",
        "input[type='text']"
    ]

    password_locators = [
        password_selector,
        "input[type='password']",
        "input[name*='password' i]",
        "input[id*='password' i]"
    ]

    username_field = first_visible_locator(
        page,
        [
            selector
            for selector in username_locators
            if selector
        ]
    )

    password_field = first_visible_locator(
        page,
        [
            selector
            for selector in password_locators
            if selector
        ]
    )

    if not username_field or not password_field:

        return True, False, (
            "Login form fields could not be detected"
        ), login_url

    username_field.fill(
        username
    )

    password_field.fill(
        password
    )

    if submit_selector:

        page.locator(
            submit_selector
        ).first.click()

    else:

        submit_button = first_visible_locator(
            page,
            [
                "button[type='submit']",
                "input[type='submit']",
                "button:has-text('Login')",
                "button:has-text('Log in')",
                "button:has-text('Sign in')",
                "button:has-text('Submit')"
            ]
        )

        if submit_button:

            submit_button.click()

        else:

            password_field.press(
                "Enter"
            )

    try:

        page.wait_for_load_state(
            "networkidle",
            timeout=PLAYWRIGHT_TIMEOUT_MS
        )

    except Exception:

        page.wait_for_timeout(
            1500
        )

    current_url = page.url

    login_failed_text = [
        "invalid",
        "incorrect",
        "failed",
        "try again"
    ]

    body_text = page.locator(
        "body"
    ).inner_text(
        timeout=3000
    ).lower()

    login_success = (
        normalize_url(current_url)
        != normalize_url(login_url)
        or not any(
            text in body_text
            for text in login_failed_text
        )
    )

    return True, login_success, None, current_url


def inspect_page(url, html):

    soup = BeautifulSoup(
        html,
        "html.parser"
    )

    page_text = soup.get_text(
        " ",
        strip=True
    ).lower()

    forms = soup.find_all("form")

    inputs = soup.find_all([
        "input",
        "textarea",
        "select"
    ])

    personal_indicators = []
    processing_indicators = []

    for field_type, keywords in PERSONAL_DATA_FIELDS.items():

        for element in inputs:

            values = [
                element.get("name", ""),
                element.get("id", ""),
                element.get("type", ""),
                element.get("placeholder", ""),
                element.get("aria-label", "")
            ]

            combined = " ".join(values).lower()

            if any(
                keyword in combined
                for keyword in keywords
            ):

                add_unique(
                    personal_indicators,
                    field_type
                )

        if any(
            keyword in page_text
            for keyword in keywords
        ):

            add_unique(
                personal_indicators,
                field_type
            )

    for keyword in PROCESSING_KEYWORDS:

        if keyword in page_text:

            add_unique(
                processing_indicators,
                keyword
            )

    links = []

    for link in soup.find_all("a", href=True):

        href = link.get("href")

        if href:

            links.append(
                href
            )

    return {
        "url": url,
        "form_count": len(forms),
        "input_count": len(inputs),
        "personal_indicators": personal_indicators,
        "processing_indicators": processing_indicators,
        "links": links
    }


def confidence_level(personal_count, processing_count, form_count):

    if personal_count >= 3 or (
        personal_count >= 2
        and form_count > 0
    ):

        return "HIGH"

    if personal_count >= 1:

        return "MEDIUM"

    if processing_count >= 2:

        return "LOW"

    return "NONE"


def personal_data_discovery_check(target, scanner_options=None):

    started_at = time.perf_counter()

    issues = []
    errors = []
    scanner_options = scanner_options or {}
    auth_options = scanner_options.get(
        "auth",
        {}
    )

    findings = {
        "pages_scanned": 0,
        "pages_discovered": 0,
        "pages_failed": 0,
        "max_pages": MAX_PAGES,
        "max_depth": MAX_DEPTH,
        "form_count": 0,
        "input_count": 0,
        "personal_data_detected": False,
        "manual_confirmation_required": True,
        "confidence": "NONE",
        "personal_data_indicators": [],
        "processing_indicators": [],
        "matched_pages": [],
        "stopped_reason": None,
        "renderer": "playwright",
        "rendering_notes": [],
        "authenticated_crawl": False,
        "auth_attempted": False,
        "auth_success": False,
        "auth_start_url": None,
        "scan_time_ms": None,
        "score": 0,
        "max_score": 5,
        "grade": "FAIL",
        "errors": errors,
        "auditor_evidence": {}
    }

    result = {
        "scanner": "personal_data_discovery_check",
        "status": "warning",
        "findings": findings,
        "issues": issues
    }

    def build_auditor_evidence(conclusion):

        findings["auditor_evidence"] = {
            "assessment_result": findings["grade"],
            "result_status": result["status"],
            "score": {
                "obtained": findings["score"],
                "maximum": findings["max_score"],
                "grade": findings["grade"]
            },
            "issue_count": len(issues),
            "issues_found": len(issues) > 0,
            "issue_summary": [
                issue.get("title", "Issue")
                for issue in issues
            ],
            "error_count": len(errors),
            "errors_found": len(errors) > 0,
            "evidence": {
                "personal_data_detected":
                    findings["personal_data_detected"],
                "manual_confirmation_required":
                    findings["manual_confirmation_required"],
                "confidence":
                    findings["confidence"],
                "pages_scanned":
                    findings["pages_scanned"],
                "pages_discovered":
                    findings["pages_discovered"],
                "pages_failed":
                    findings["pages_failed"],
                "max_pages":
                    findings["max_pages"],
                "max_depth":
                    findings["max_depth"],
                "form_count":
                    findings["form_count"],
                "input_count":
                    findings["input_count"],
                "personal_data_indicators":
                    findings["personal_data_indicators"],
                "processing_indicators":
                    findings["processing_indicators"],
                "matched_pages":
                    findings["matched_pages"][:20],
                "stopped_reason":
                    findings["stopped_reason"],
                "renderer":
                    findings["renderer"],
                "rendering_notes":
                    findings["rendering_notes"][:10],
                "authenticated_crawl":
                    findings["authenticated_crawl"],
                "auth_attempted":
                    findings["auth_attempted"],
                "auth_success":
                    findings["auth_success"],
                "auth_start_url":
                    findings["auth_start_url"]
            },
            "decision": {
                "dpdp_applicability":
                    (
                        "LIKELY_APPLICABLE"
                        if findings["personal_data_detected"]
                        else "MANUAL_REVIEW_REQUIRED"
                    ),
                "recommended_action":
                    (
                        "RUN_DPDP_SCANNERS"
                        if findings["personal_data_detected"]
                        else "CONFIRM_WITH_AUDITEE"
                    )
            },
            "conclusion": conclusion
        }

    try:

        start_url = normalize_url(
            target
        )

        base_domain = urlparse(
            start_url
        ).netloc.lower()

        robots = load_robots(
            start_url
        )

        visited = set()
        queued = {
            start_url
        }
        depths = {
            start_url: 0
        }

        playwright_manager = None
        browser = None
        context = None
        page = None

        if sync_playwright:

            try:

                playwright_manager = sync_playwright().start()

                browser = playwright_manager.chromium.launch(
                    headless=True
                )

                context = browser.new_context(
                    user_agent=DEFAULT_HEADERS["User-Agent"]
                )

                page = context.new_page()

                (
                    auth_attempted,
                    auth_success,
                    auth_message,
                    auth_start_url
                ) = perform_login(
                    page,
                    auth_options,
                    start_url
                )

                findings["auth_attempted"] = auth_attempted
                findings["auth_success"] = auth_success
                findings["authenticated_crawl"] = auth_success
                findings["auth_start_url"] = auth_start_url

                if auth_message:

                    add_unique(
                        findings["rendering_notes"],
                        auth_message
                    )

                if auth_success and auth_start_url:

                    normalized_auth_url = normalize_url(
                        auth_start_url
                    )

                    if same_domain(
                        normalized_auth_url,
                        base_domain
                    ):

                        queued.add(
                            normalized_auth_url
                        )

                        depths[normalized_auth_url] = 0

            except Exception as e:

                findings["renderer"] = "requests_fallback"

                add_unique(
                    findings["rendering_notes"],
                    f"Playwright unavailable: {e}"
                )

        else:

            findings["renderer"] = "requests_fallback"

            add_unique(
                findings["rendering_notes"],
                "Playwright is not importable"
            )

        try:

            while (
                queued
                and len(visited) < MAX_PAGES
            ):

                url = sorted(
                    queued,
                    key=priority_score
                )[0]

                queued.remove(
                    url
                )

                if url in visited:

                    continue

                if robots and not robots.can_fetch(
                    DEFAULT_HEADERS["User-Agent"],
                    url
                ):

                    visited.add(url)

                    continue

                visited.add(url)

                try:

                    if page:

                        try:

                            final_url, status_code, html = (
                                fetch_page_with_playwright(
                                    page,
                                    url
                                )
                            )

                        except (
                            PlaywrightTimeoutError,
                            PlaywrightError
                        ) as e:

                            add_unique(
                                findings["rendering_notes"],
                                f"Playwright fetch failed: {e}"
                            )

                            final_url, status_code, html = (
                                fetch_page_with_requests(
                                    url
                                )
                            )

                    else:

                        final_url, status_code, html = (
                            fetch_page_with_requests(
                                url
                            )
                        )

                    if not html:

                        continue

                    page_result = inspect_page(
                        final_url,
                        html
                    )

                    findings["pages_scanned"] += 1

                    findings["form_count"] += page_result[
                        "form_count"
                    ]

                    findings["input_count"] += page_result[
                        "input_count"
                    ]

                    for indicator in page_result[
                        "personal_indicators"
                    ]:

                        add_unique(
                            findings["personal_data_indicators"],
                            indicator
                        )

                    for indicator in page_result[
                        "processing_indicators"
                    ]:

                        add_unique(
                            findings["processing_indicators"],
                            indicator
                        )

                    if page_result["personal_indicators"]:

                        add_unique(
                            findings["matched_pages"],
                            final_url
                        )

                    current_depth = depths.get(
                        url,
                        0
                    )

                    if current_depth >= MAX_DEPTH:

                        continue

                    for href in page_result["links"]:

                        absolute_url = normalize_url(
                            urljoin(
                                final_url,
                                href
                            )
                        )

                        if not same_domain(
                            absolute_url,
                            base_domain
                        ):

                            continue

                        if should_skip_url(
                            absolute_url
                        ):

                            continue

                        if (
                            absolute_url in visited
                            or absolute_url in queued
                        ):

                            continue

                        if (
                            len(visited)
                            + len(queued)
                        ) >= MAX_PAGES:

                            continue

                        queued.add(
                            absolute_url
                        )

                        depths[absolute_url] = (
                            current_depth + 1
                        )

                except (Timeout, ConnectionError, RequestException) as e:

                    findings["pages_failed"] += 1

                    add_unique(
                        errors,
                        str(e)
                    )

                except Exception as e:

                    findings["pages_failed"] += 1

                    add_unique(
                        errors,
                        str(e)
                    )

        finally:

            if page:

                page.close()

            if context:

                context.close()

            if browser:

                browser.close()

            if playwright_manager:

                playwright_manager.stop()

        findings["pages_discovered"] = len(
            visited.union(queued)
        )

        findings["personal_data_detected"] = bool(
            findings["personal_data_indicators"]
        )

        findings["confidence"] = confidence_level(
            len(findings["personal_data_indicators"]),
            len(findings["processing_indicators"]),
            findings["form_count"]
        )

        if (
            findings["auth_attempted"]
            and not findings["auth_success"]
        ):

            issues.append({
                "severity": "medium",
                "title": "Authenticated crawl not completed",
                "recommendation": (
                    "Verify login URL, credentials, or provide "
                    "explicit username/password/submit selectors."
                )
            })

        if findings["personal_data_detected"]:

            findings["score"] = 5
            findings["grade"] = "PASS"
            result["status"] = "pass"
            findings["stopped_reason"] = (
                "max_pages_reached"
                if findings["pages_discovered"] >= MAX_PAGES
                else "crawl_completed"
            )

            conclusion = (
                "The public website shows indicators that the "
                "application may collect or process personal data."
            )

        else:

            findings["score"] = 0
            findings["grade"] = "FAIL"
            result["status"] = "warning"
            findings["stopped_reason"] = (
                "max_pages_reached"
                if findings["pages_discovered"] >= MAX_PAGES
                else "crawl_completed"
            )

            issues.append({
                "severity": "medium",
                "title": "Personal data processing not confirmed",
                "recommendation": (
                    "Confirm with the auditee whether personal data "
                    "is collected behind login, through APIs, mobile "
                    "apps, or offline workflows."
                )
            })

            conclusion = (
                "No clear personal data collection indicators were "
                "found on public pages. Manual confirmation is "
                "required before marking DPDP as not applicable."
            )

        findings["scan_time_ms"] = round(
            (
                time.perf_counter()
                - started_at
            )
            * 1000,
            2
        )

        build_auditor_evidence(
            conclusion
        )

    except Exception as e:

        result["status"] = "error"
        findings["grade"] = "FAIL"
        findings["score"] = 0

        add_unique(
            errors,
            str(e)
        )

        issues.append({
            "severity": "high",
            "title": "Personal data discovery failed",
            "recommendation": str(e)
        })

        findings["scan_time_ms"] = round(
            (
                time.perf_counter()
                - started_at
            )
            * 1000,
            2
        )

        build_auditor_evidence(
            "Personal data discovery could not be completed due "
            "to an unexpected error."
        )

    return result
