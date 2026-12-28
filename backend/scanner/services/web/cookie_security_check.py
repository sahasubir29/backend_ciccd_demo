from requests.exceptions import (
    Timeout,
    ConnectionError
)

from scanner.services.web.web import (
    fetch_url
)


def cookie_security_check(url):

    result = {

        "scanner":
            "cookie_security_check",

        "status": "pass",

        "findings": {

            "cookies": [],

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

        cookies = findings["cookies"]

        secure_cookie_count = sum(
            1
            for cookie in cookies
            if cookie["secure"]
        )

        httponly_cookie_count = sum(
            1
            for cookie in cookies
            if cookie["httponly"]
        )

        samesite_cookie_count = sum(
            1
            for cookie in cookies
            if cookie["samesite"]
        )

        insecure_cookie_count = sum(
            1
            for cookie in cookies
            if not cookie["secure"]
        )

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

                "cookie_count":
                    len(cookies),

                "secure_cookie_count":
                    secure_cookie_count,

                "httponly_cookie_count":
                    httponly_cookie_count,

                "samesite_cookie_count":
                    samesite_cookie_count,

                "insecure_cookie_count":
                    insecure_cookie_count
            },

            "conclusion":
                conclusion
        }

    def finalize_score():

        cookies = findings["cookies"]

        if not cookies:

            findings["score"] = 0

            findings["grade"] = "FAIL"

            return

        total_checks = len(cookies) * 3

        passed_checks = 0

        for cookie in cookies:

            if cookie["secure"]:

                passed_checks += 1

            if cookie["httponly"]:

                passed_checks += 1

            if cookie["samesite"]:

                passed_checks += 1

        findings["score"] = round(
            (
                passed_checks
                / total_checks
            )
            * findings["max_score"]
        )

        if findings["score"] == findings["max_score"]:

            findings["grade"] = "PASS"

        elif findings["score"] >= 3:

            findings["grade"] = "PARTIAL"

        else:

            findings["grade"] = "FAIL"

    try:

        response = fetch_url(
            url,
            timeout=20
        )

        cookies = response.cookies

        # ==========================================
        # NO COOKIES FOUND
        # ==========================================

        if not cookies:

            result["status"] = "warning"

            issues.append({

                "severity": "low",

                "title":
                    "No cookies detected",

                "description":
                    "Application did not "
                    "return cookies.",

                "recommendation":
                    "Verify whether the "
                    "application uses cookies."
            })

            finalize_score()

            update_auditor_evidence(
                "No cookies were detected. Verify whether "
                "the application is expected to use cookies."
            )

            return result

        # ==========================================
        # COOKIE ANALYSIS
        # ==========================================

        for cookie in cookies:

            secure_flag = cookie.secure

            httponly_flag = (

                "HttpOnly"
                in cookie._rest

                or

                "httponly"
                in cookie._rest
            )

            samesite = (

                cookie._rest.get(
                    "SameSite"
                )

                or

                cookie._rest.get(
                    "samesite"
                )
            )

            cookie_data = {

                "name": cookie.name,

                "domain": cookie.domain,

                "path": cookie.path,

                "secure": secure_flag,

                "httponly": httponly_flag,

                "samesite": samesite
            }

            findings["cookies"].append(
                cookie_data
            )

            # ==========================================
            # SECURE FLAG CHECK
            # ==========================================

            if not secure_flag:

                issues.append({

                    "severity": "high",

                    "title":
                        f"Cookie '{cookie.name}' "
                        f"missing Secure flag",

                    "description":
                        "Cookie can be transmitted "
                        "over insecure HTTP.",

                    "recommendation":
                        "Enable Secure flag "
                        "for this cookie."
                })

            # ==========================================
            # HTTPONLY CHECK
            # ==========================================

            if not httponly_flag:

                issues.append({

                    "severity": "medium",

                    "title":
                        f"Cookie '{cookie.name}' "
                        f"missing HttpOnly flag",

                    "description":
                        "Cookie can potentially "
                        "be accessed by JavaScript.",

                    "recommendation":
                        "Enable HttpOnly "
                        "for this cookie."
                })

            # ==========================================
            # SAMESITE CHECK
            # ==========================================

            if not samesite:

                issues.append({

                    "severity": "medium",

                    "title":
                        f"Cookie '{cookie.name}' "
                        f"missing SameSite attribute",

                    "description":
                        "Cookie lacks CSRF "
                        "protection policy.",

                    "recommendation":
                        "Set SameSite policy "
                        "for this cookie."
                })

            # ==========================================
            # WEAK SAMESITE POLICY
            # ==========================================

            elif str(samesite).lower() == "none":

                severity = "low"

                if not secure_flag:

                    severity = "high"

                issues.append({

                    "severity": severity,

                    "title":
                        f"Cookie '{cookie.name}' "
                        f"uses SameSite=None",

                    "description":
                        "Cookie is allowed in "
                        "cross-site requests.",

                    "recommendation":
                        "Verify whether cross-site "
                        "cookie usage is required."
                })

        # ==========================================
        # FINAL STATUS
        # ==========================================

        high_issues = any(

            issue["severity"] == "high"

            for issue in issues
        )

        if high_issues:

            result["status"] = "fail"

        elif issues:

            result["status"] = "warning"

        finalize_score()

        if findings["grade"] == "PASS":

            result["status"] = "pass"

            conclusion = (
                "Cookies are configured with secure attributes."
            )

        elif findings["grade"] == "PARTIAL":

            result["status"] = "warning"

            conclusion = (
                "Cookies are partially protected but some "
                "security attributes are missing."
            )

        else:

            result["status"] = "fail"

            conclusion = (
                "Cookie security attributes are insufficient."
            )

        update_auditor_evidence(
            conclusion
        )

    # ==========================================
    # REQUEST TIMEOUT
    # ==========================================

    except Timeout:

        result["status"] = "error"

        findings["errors"].append(
            "Request timeout"
        )

        issues.append({

            "severity": "medium",

            "title":
                "Request timeout",

            "description":
                "Target server did not "
                "respond within timeout.",

            "recommendation":
                "Investigate server latency."
        })

        update_auditor_evidence(
            "Cookie security validation could not be completed "
            "because the server timed out."
        )

    # ==========================================
    # CONNECTION FAILURE
    # ==========================================

    except ConnectionError:

        result["status"] = "fail"

        findings["errors"].append(
            "Connection failed"
        )

        issues.append({

            "severity": "high",

            "title":
                "Connection failed",

            "description":
                "Unable to connect to target.",

            "recommendation":
                "Verify server availability."
        })

        update_auditor_evidence(
            "Cookie security validation could not be completed "
            "because the target was unreachable."
        )

    # ==========================================
    # GENERIC ERROR
    # ==========================================

    except Exception as e:

        result["status"] = "error"

        findings["errors"].append(
            str(e)
        )

        issues.append({

            "severity": "medium",

            "title":
                "Unexpected error",

            "description":
                "Unhandled scanner exception.",

            "recommendation":
                str(e)
        })

        update_auditor_evidence(
            "Cookie security validation failed due to an "
            "unexpected error."
        )

    return result
