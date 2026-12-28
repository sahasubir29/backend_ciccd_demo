from scanner.services.web.web import (
    fetch_url
)

from requests.exceptions import (
    Timeout,
    ConnectionError
)


REQUIRED_HEADERS = [

    "Strict-Transport-Security",

    "Content-Security-Policy",

    "X-Frame-Options",

    "X-Content-Type-Options",

    "Referrer-Policy",

    "Permissions-Policy"
]


def security_headers_check(url):

    result = {

        "scanner":
            "security_headers_check",

        "status": "pass",

        "findings": {

            "present_headers": [],

            "missing_headers": [],

            "status_code": None,

            "score": 0,

            "max_score": 5,

            "grade": "FAIL",

            "errors": [],

            "auditor_evidence": {}
        },

        "issues": []
    }

    findings = result["findings"]

    issues = result["issues"]

    def update_auditor_evidence(conclusion=None):

        findings["auditor_evidence"] = {

            "assessment_result":
                findings["grade"],

            "result_status":
                result["status"],

            "score": {

                "obtained":
                    findings["score"],

                "maximum":
                    findings["max_score"],

                "grade":
                    findings["grade"]
            },

            "issue_count":
                len(issues),

            "issues_found":
                len(issues) > 0,

            "issue_summary":
                [
                    issue.get(
                        "title",
                        "Issue"
                    )
                    for issue in issues
                ],

            "error_count":
                len(findings["errors"]),

            "errors_found":
                len(findings["errors"]) > 0,

            "evidence": {

                "status_code":
                    findings["status_code"],

                "required_header_count":
                    len(REQUIRED_HEADERS),

                "present_header_count":
                    len(findings["present_headers"]),

                "missing_header_count":
                    len(findings["missing_headers"]),

                "missing_headers":
                    findings["missing_headers"]
            },

            "conclusion":
                conclusion
        }

    try:

        response = fetch_url(
            url,
            timeout=20
        )

        findings["status_code"] = (
            response.status_code
        )

        received_headers = {

            k.lower(): v

            for k, v in
            response.headers.items()
        }

        for header in REQUIRED_HEADERS:

            if (
                header.lower()
                in received_headers
            ):

                findings[
                    "present_headers"
                ].append(header)

            else:

                findings[
                    "missing_headers"
                ].append(header)

                severity = "medium"

                if header in [
                    "Content-Security-Policy",
                    "Strict-Transport-Security"
                ]:

                    severity = "high"

                issues.append({

                    "severity": severity,

                    "title":
                        f"Missing {header}",

                    "recommendation":
                        f"Add {header} header."
                })

        if issues:

            result["status"] = "warning"

        score = round(
            (
                len(findings["present_headers"])
                / len(REQUIRED_HEADERS)
            )
            * findings["max_score"]
        )

        findings["score"] = score

        if score == findings["max_score"]:

            findings["grade"] = "PASS"

            result["status"] = "pass"

            conclusion = (
                "All required security headers are present."
            )

        elif score >= 3:

            findings["grade"] = "PARTIAL"

            result["status"] = "warning"

            conclusion = (
                "Some recommended security headers are missing."
            )

        else:

            findings["grade"] = "FAIL"

            result["status"] = "fail"

            conclusion = (
                "Important security headers are missing."
            )

        update_auditor_evidence(
            conclusion
        )

    except Timeout:

        result["status"] = "error"

        findings["errors"].append(
            "Request timeout"
        )

        issues.append({

            "severity": "medium",

            "title":
                "Request timeout",

            "recommendation":
                "Server took too long "
                "to respond."
        })

        update_auditor_evidence(
            "Security header validation could not be completed "
            "because the server timed out."
        )

    except ConnectionError:

        result["status"] = "fail"

        findings["errors"].append(
            "Connection failed"
        )

        issues.append({

            "severity": "high",

            "title":
                "Connection failed",

            "recommendation":
                "Verify target availability."
        })

        update_auditor_evidence(
            "Security header validation could not be completed "
            "because the target was unreachable."
        )

    except Exception as e:

        result["status"] = "error"

        findings["errors"].append(
            str(e)
        )

        issues.append({

            "severity": "medium",

            "title":
                "Unexpected error",

            "recommendation":
                str(e)
        })

        update_auditor_evidence(
            "Security header validation failed due to an "
            "unexpected error."
        )

    return result
