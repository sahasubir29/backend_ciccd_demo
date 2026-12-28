import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin


PRIVACY_KEYWORDS = [
    "privacy policy",
    "privacy notice",
    "privacy statement",
    "data privacy",
]


COMMON_PATHS = [
    "/privacy",
    "/privacy-policy",
    "/privacy-policy/",
    "/privacy_notice",
    "/privacy-notice",
]


def privacy_policy_check(target):
    issues = []
    errors = []

    def build_auditor_evidence(
        status,
        privacy_policy_found=False,
        privacy_policy_url=None,
        conclusion=None
    ):

        score = 5 if privacy_policy_found else 0

        grade = "PASS" if privacy_policy_found else "FAIL"

        return {
            "assessment_result": grade,
            "result_status": status,
            "score": {
                "obtained": score,
                "maximum": 5,
                "grade": grade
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
                "privacy_policy_found": privacy_policy_found,
                "privacy_policy_url": privacy_policy_url
            },
            "conclusion": conclusion
        }

    try:
        response = requests.get(
            target,
            timeout=10,
            allow_redirects=True
        )

        soup = BeautifulSoup(response.text, "html.parser")

        found_link = None

        # Check links on page
        for link in soup.find_all("a", href=True):
            text = link.get_text(strip=True).lower()

            if any(keyword in text for keyword in PRIVACY_KEYWORDS):
                found_link = urljoin(target, link["href"])
                break

        # Check common privacy paths
        if not found_link:
            for path in COMMON_PATHS:
                test_url = urljoin(target, path)

                try:
                    r = requests.get(test_url, timeout=5)

                    if r.status_code == 200:
                        found_link = test_url
                        break

                except Exception:
                    pass

        if not found_link:
            issues.append({
                "title": "Privacy Policy Not Found",
                "severity": "high",
                "recommendation": (
                    "Publish an accessible privacy policy "
                    "describing personal data processing."
                )
            })

        status = "pass" if found_link else "warning"

        conclusion = (
            "A privacy policy is publicly accessible."
            if found_link
            else "A publicly accessible privacy policy was not found."
        )

        return {
            "status": status,
            "scanner": "privacy_policy_check",
            "issues": issues,
            "findings": {
                "privacy_policy_found": bool(found_link),
                "privacy_policy_url": found_link,
                "score": 5 if found_link else 0,
                "max_score": 5,
                "grade": "PASS" if found_link else "FAIL",
                "errors": errors,
                "auditor_evidence": build_auditor_evidence(
                    status=status,
                    privacy_policy_found=bool(found_link),
                    privacy_policy_url=found_link,
                    conclusion=conclusion
                )
            }
        }

    except Exception as e:
        errors.append(str(e))

        issues.append({
            "title": "Scanner Error",
            "severity": "high",
            "recommendation": str(e)
        })

        return {
            "status": "error",
            "scanner": "privacy_policy_check",
            "issues": issues,
            "findings": {
                "privacy_policy_found": False,
                "privacy_policy_url": None,
                "score": 0,
                "max_score": 5,
                "grade": "FAIL",
                "errors": errors,
                "auditor_evidence": build_auditor_evidence(
                    status="error",
                    privacy_policy_found=False,
                    privacy_policy_url=None,
                    conclusion=(
                        "Privacy policy validation failed due to an "
                        "unexpected error."
                    )
                )
            }
        }
