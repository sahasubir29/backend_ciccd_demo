import time

from urllib.parse import urlparse

from requests.exceptions import (
    SSLError,
    Timeout,
    ConnectionError
)

from scanner.services.web.web import (
    fetch_url
)


def normalize_domain(url):

    parsed = urlparse(url)

    if not parsed.scheme:
        parsed = urlparse(
            f"https://{url}"
        )

    return parsed.netloc


def https_check(url):

    domain = normalize_domain(url)

    https_url = f"https://{domain}"
    http_url = f"http://{domain}"

    result = {

        "scanner": "https_check",

        "status": "pass",

        "findings": {

            "reachable": False,

            "https_supported": False,

            "https_enforced": False,

            "http_redirects_to_https": False,

            "final_https_url": None,

            "https_status_code": None,

            "response_time_ms": None,

            "redirect_chain": [],

            "redirect_count": 0,

            "redirect_chain_count": 0,

            "errors": [],

            "auditor_evidence": {

                "assessment_result":
                    None,

                "issue_count":
                    0,

                "issues_found":
                    False,

                "issue_summary":
                    [],

                "error_count":
                    0,

                "errors_found":
                    False,

                "result_status":
                    None,

                "score": {

                    "obtained":
                        0,

                    "maximum":
                        5,

                    "grade":
                        None
                },

                "evidence": {

                    "requested_url":
                        http_url,

                    "final_url":
                        None,

                    "https_supported":
                        False,

                    "https_enforced":
                        False
                },

                "redirects": {

                    "redirect_count":
                        0,

                    "redirect_chain_count":
                        0
                },

                "conclusion":
                    None
            },

            "technical_evidence": {

                "status_code":
                    None,

                "response_time_ms":
                    None,

                "redirect_count":
                    0,

                "redirect_chain_count":
                    0,

                "redirect_chain":
                    []
            }
        },

        "issues": []
    }

    findings = result["findings"]
    issues = result["issues"]

    # ==========================================
    # HTTPS CHECK
    # ==========================================

    try:

        start = time.perf_counter()

        https_response = fetch_url(
            https_url,
            timeout=10
        )

        response_time = round(
            (time.perf_counter() - start) * 1000,
            2
        )

        status_code = getattr(
            https_response,
            "status_code",
            None
        )

        findings["https_supported"] = True

        findings["https_status_code"] = status_code

        findings["final_https_url"] = getattr(
            https_response,
            "url",
            https_url
        )

        findings["response_time_ms"] = response_time

        findings["auditor_evidence"]["evidence"]["final_url"] = (
            findings["final_https_url"]
        )

        findings["auditor_evidence"]["evidence"]["https_supported"] = True

        findings["technical_evidence"]["status_code"] = status_code

        findings["technical_evidence"]["response_time_ms"] = response_time

        if (
            status_code is not None
            and status_code < 500
        ):
            findings["reachable"] = True

    except SSLError:

        issues.append({

            "severity": "high",

            "title":
                "Invalid SSL certificate",

            "recommendation":
                "Install a valid SSL certificate."
        })

        result["status"] = "fail"

    except Timeout:

        issues.append({

            "severity": "medium",

            "title":
                "HTTPS connection timeout",

            "recommendation":
                "Investigate server response delays."
        })

        result["status"] = "warning"

    except ConnectionError:

        issues.append({

            "severity": "high",

            "title":
                "HTTPS connection failed",

            "recommendation":
                "Verify server availability."
        })

        result["status"] = "fail"

    except Exception as e:

        findings["errors"].append(
            str(e)
        )

        result["status"] = "error"

    # ==========================================
    # HTTP REDIRECT CHECK
    # ==========================================

    try:

        http_response = fetch_url(
            http_url,
            timeout=10
        )

        final_url = getattr(
            http_response,
            "url",
            ""
        )

        redirects_to_https = (
            final_url.startswith(
                "https://"
            )
        )

        findings["http_redirects_to_https"] = (
            redirects_to_https
        )

        findings["https_enforced"] = (
            redirects_to_https
        )

        history = getattr(
            http_response,
            "history",
            []
        )

        redirect_chain = []

        for resp in history:

            redirect_chain.append({

                "url":
                    resp.url,

                "status_code":
                    resp.status_code
            })

        redirect_chain.append({

            "url":
                final_url,

            "status_code":
                getattr(
                    http_response,
                    "status_code",
                    None
                )
        })

        findings["redirect_chain"] = (
            redirect_chain
        )

        findings["redirect_count"] = (
            len(history)
        )

        findings["redirect_chain_count"] = (
            len(redirect_chain)
        )

        findings["auditor_evidence"]["evidence"]["https_enforced"] = (
            redirects_to_https
        )

        findings["auditor_evidence"]["redirects"]["redirect_count"] = (
            findings["redirect_count"]
        )

        findings["auditor_evidence"]["redirects"]["redirect_chain_count"] = (
            findings["redirect_chain_count"]
        )

        findings["technical_evidence"]["redirect_count"] = (
            findings["redirect_count"]
        )

        findings["technical_evidence"]["redirect_chain_count"] = (
            findings["redirect_chain_count"]
        )

        findings["technical_evidence"]["redirect_chain"] = (
            redirect_chain
        )

        if not redirects_to_https:

            issues.append({

                "severity": "medium",

                "title":
                    "HTTP not redirected to HTTPS",

                "recommendation":
                    "Force all HTTP traffic to HTTPS."
            })

            if result["status"] == "pass":
                result["status"] = "warning"

    except Exception as e:

        findings["errors"].append(
            str(e)
        )

    # ==========================================
    # AUDITOR SCORING
    # ==========================================

    score = 0

    if findings["https_supported"]:
        score += 2

    if findings["https_enforced"]:
        score += 2

    if findings["reachable"]:
        score += 1

    findings["auditor_evidence"]["score"]["obtained"] = (
        score
    )

    if score == 5:

        findings["auditor_evidence"]["score"]["grade"] = (
            "PASS"
        )

        findings["auditor_evidence"]["assessment_result"] = (
            "PASS"
        )

        findings["auditor_evidence"]["conclusion"] = (
            "The website enforces HTTPS and protects "
            "data during transmission."
        )

    elif score >= 3:

        findings["auditor_evidence"]["score"]["grade"] = (
            "PARTIAL"
        )

        findings["auditor_evidence"]["assessment_result"] = (
            "PARTIAL"
        )

        findings["auditor_evidence"]["conclusion"] = (
            "HTTPS is available but some controls "
            "require improvement."
        )

    else:

        findings["auditor_evidence"]["score"]["grade"] = (
            "FAIL"
        )

        findings["auditor_evidence"]["assessment_result"] = (
            "FAIL"
        )

        findings["auditor_evidence"]["conclusion"] = (
            "HTTPS protection is insufficient."
        )

    # ==========================================
    # FINAL VALIDATION
    # ==========================================

    if not findings["https_supported"]:
        result["status"] = "fail"

    findings["auditor_evidence"]["issue_count"] = (
        len(issues)
    )

    findings["auditor_evidence"]["issues_found"] = (
        len(issues) > 0
    )

    findings["auditor_evidence"]["issue_summary"] = (
        [
            issue.get(
                "title",
                "Issue"
            )
            for issue in issues
        ]
    )

    findings["auditor_evidence"]["error_count"] = (
        len(findings["errors"])
    )

    findings["auditor_evidence"]["errors_found"] = (
        len(findings["errors"]) > 0
    )

    findings["auditor_evidence"]["result_status"] = (
        result["status"]
    )

    findings["auditor_evidence"]["redirects"]["redirect_count"] = (
        findings["redirect_count"]
    )

    findings["auditor_evidence"]["redirects"]["redirect_chain_count"] = (
        findings["redirect_chain_count"]
    )

    findings["technical_evidence"]["redirect_count"] = (
        findings["redirect_count"]
    )

    findings["technical_evidence"]["redirect_chain_count"] = (
        findings["redirect_chain_count"]
    )

    return result
