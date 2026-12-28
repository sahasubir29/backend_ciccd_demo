VALID_SEVERITIES = {
    "INFO",
    "LOW",
    "MEDIUM",
    "HIGH",
    "CRITICAL",
}


def normalize_severity(value):
    severity = str(value or "LOW").upper()

    if severity in VALID_SEVERITIES:
        return severity

    if severity == "WARNING":
        return "MEDIUM"

    if severity == "ERROR":
        return "HIGH"

    return "LOW"


def normalize_issue(issue, scanner_key):
    if isinstance(issue, str):
        return {
            "finding_type": scanner_key,
            "title": issue[:255] or "Issue",
            "severity": "LOW",
            "description": issue,
            "recommendation": "",
            "dpdp_reference": "",
            "metadata": {},
            "evidence": [],
        }

    if not isinstance(issue, dict):
        return {
            "finding_type": scanner_key,
            "title": "Issue",
            "severity": "LOW",
            "description": str(issue),
            "recommendation": "",
            "dpdp_reference": "",
            "metadata": {},
            "evidence": [],
        }

    title = (
        issue.get("title")
        or issue.get("name")
        or issue.get("field")
        or "Issue"
    )

    evidence = issue.get("evidence", [])

    if not isinstance(evidence, list):
        evidence = []

    return {
        "finding_type": issue.get("finding_type") or scanner_key,
        "title": str(title)[:255],
        "severity": normalize_severity(issue.get("severity")),
        "description": issue.get("description") or "",
        "recommendation": issue.get("recommendation") or "",
        "dpdp_reference": (
            issue.get("dpdp_reference")
            or issue.get("dpdpReference")
            or issue.get("reference")
            or issue.get("clause")
            or ""
        ),
        "metadata": issue.get("metadata") or issue,
        "evidence": evidence,
    }


def extract_issues(raw):
    if not isinstance(raw, dict):
        return []

    issues = raw.get("issues")

    if isinstance(issues, list):
        return issues

    return []


def normalize_status(raw, issues):
    if not isinstance(raw, dict):
        return "error"

    status = str(raw.get("status") or "").lower()

    if status in ["error", "failed", "fail"]:
        return "failed"

    if status in ["warning", "partial"]:
        return "warning"

    if issues:
        return "failed"

    return "passed"


def normalize_scan_result(
    scanner_key,
    raw,
    scanner_version="1.0.0",
    ruleset_version="dpdp-2025-v1",
):
    raw = raw if isinstance(raw, dict) else {"raw": raw}

    normalized_issues = [
        normalize_issue(issue, scanner_key)
        for issue in extract_issues(raw)
    ]

    return {
        "scanner": scanner_key,
        "status": normalize_status(raw, normalized_issues),
        "summary": raw.get("summary") or "",
        "issues": normalized_issues,
        "raw": raw,
        "metadata": {
            "scanner_version": scanner_version or "1.0.0",
            "ruleset_version": ruleset_version or "dpdp-2025-v1",
        },
    }