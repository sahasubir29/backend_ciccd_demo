from consent.pipeline.scanner import scan_website


def consent_check(target):
    issues = []
    errors = []

    try:
        result = scan_website(target)

        policy_found = result.get("policy_found", False)
        forms_found = result.get("forms_found", 0)
        policy_url = result.get("policy_url")

        if not policy_found:
            issues.append(
                {
                    "title": "Privacy Policy Not Found",
                    "severity": "HIGH",
                    "recommendation": "Privacy policy should be available and accessible from the website."
                }
            )

        if forms_found == 0:
            issues.append(
                {
                    "title": "No Forms Found",
                    "severity": "INFO",
                    "recommendation": "No consent collection form was found during the scan."
                }
            )

        assessment_result = "FAIL" if issues else "PASS"

        return {
            "status": "completed",
            "scanner": "consent_check",
            "issues": issues,
            "findings": {
                "policy_found": policy_found,
                "policy_url": policy_url,
                "forms_found": forms_found,
                "pages_crawled": result.get("pages_crawled"),
                "consent_results": result.get("results"),

                "auditor_evidence": {
                    "assessment_result": assessment_result,
                    "result_status": "completed",
                    "issue_count": len(issues),
                    "issues_found": len(issues) > 0,
                    "issue_summary": [
                        issue.get("title")
                        for issue in issues
                    ],
                    "evidence": {
                        "target": target,
                        "policy_found": policy_found,
                        "policy_url": policy_url,
                        "forms_found": forms_found,
                        "pages_crawled": result.get("pages_crawled"),
                        "consent_results": result.get("results"),
                    },
                    "conclusion": (
                        "Consent mechanism scan completed successfully."
                        if not issues
                        else "Consent mechanism scan completed with issues."
                    )
                }
            }
        }

    except Exception as e:
        import traceback

        error_message = f"{type(e).__name__}: {repr(e)}"
        full_traceback = traceback.format_exc()

        print("========== CONSENT CHECK REAL ERROR ==========", flush=True)
        print(error_message, flush=True)
        print(full_traceback, flush=True)
        print("==============================================", flush=True)

        errors.append(error_message)

        issues.append(
            {
                "title": "Consent Scanner Error",
                "severity": "HIGH",
                "recommendation": error_message
            }
        )

        return {
            "status": "error",
            "scanner": "consent_check",
            "issues": issues,
            "findings": {
                "errors": errors,
                "auditor_evidence": {
                    "assessment_result": "FAIL",
                    "result_status": "error",
                    "issue_count": len(issues),
                    "issues_found": True,
                    "issue_summary": [
                        "Consent Scanner Error"
                    ],
                    "evidence": {
                        "target": target,
                        "errors": errors
                    },
                    "conclusion": "Consent scan failed due to an error."
                }
            }
        }