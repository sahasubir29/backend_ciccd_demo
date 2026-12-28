"""Client for fetching selected Consent Management scanner step results.

This module belongs to DPACOMPASS. It only consumes the existing
Consent Management read APIs; it does not start or duplicate a scan.
"""

from urllib.parse import quote, urlencode

import requests
from django.conf import settings


# Only fetch steps required by the currently automated DPACOMPASS SubChecks.
REQUIRED_CONSENT_STEPS = (1, 2, 4, 5, 7, 13)
DEFAULT_TIMEOUT = 30


class ConsentScannerAPIError(Exception):
    """Raised when Consent Management cannot provide usable scanner data."""


def _get_json(url, *, timeout=DEFAULT_TIMEOUT):
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ConsentScannerAPIError(
            f"Unable to fetch Consent Management data: {exc}"
        ) from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise ConsentScannerAPIError(
            "Consent Management returned invalid JSON."
        ) from exc

    if not isinstance(payload, dict):
        raise ConsentScannerAPIError(
            "Consent Management returned an unexpected response format."
        )

    return payload


def _fetch_step1_findings(base_url, safe_audit_id, timeout=DEFAULT_TIMEOUT):
    """Fetch all paginated STEP-01 findings from the dedicated findings API.

    The ordinary STEP-01 result endpoint intentionally removes the large
    collection_points array. The findings endpoint is the supported way to
    retrieve those records without downloading the full audit payload.
    """
    findings_url = (
        f"{base_url}/api/audits/consent/result/"
        f"{safe_audit_id}/step/1/findings/"
    )
    page = 1
    findings = []
    total_pages = 1

    while page <= total_pages:
        query = urlencode({"page": page, "page_size": 100})
        payload = _get_json(f"{findings_url}?{query}", timeout=timeout)

        if payload.get("success") is not True:
            raise ConsentScannerAPIError(
                "Consent Management returned unsuccessful STEP-01 findings."
            )

        page_results = payload.get("results") or []
        if not isinstance(page_results, list):
            raise ConsentScannerAPIError(
                "Consent Management returned invalid STEP-01 findings."
            )

        findings.extend(page_results)
        total_pages = int(payload.get("total_pages") or 0)
        page += 1

    return findings


def fetch_consent_scanner_steps(
    public_audit_id,
    step_numbers=REQUIRED_CONSENT_STEPS,
    timeout=DEFAULT_TIMEOUT,
):
    """Fetch the summary and selected step results for one public audit.

    Returns a dictionary keyed by STEP-XX. Each value contains the scanner
    step status and its result dictionary. A step that has not completed is
    returned with its current status and an empty result; it is not treated
    as a negative compliance finding.
    """
    if not public_audit_id:
        raise ValueError("public_audit_id is required.")

    base_url = getattr(settings, "CONSENT_MANAGEMENT_URL", "").rstrip("/")
    if not base_url:
        raise ConsentScannerAPIError(
            "CONSENT_MANAGEMENT_URL is not configured in DPACOMPASS settings."
        )

    safe_audit_id = quote(str(public_audit_id), safe="")
    summary_url = (
        f"{base_url}/api/audits/consent/result/{safe_audit_id}/"
    )
    summary = _get_json(summary_url, timeout=timeout)

    if summary.get("success") is not True:
        raise ConsentScannerAPIError(
            "Consent Management audit summary was unsuccessful."
        )

    summary_steps = summary.get("steps") or {}
    if not isinstance(summary_steps, dict):
        raise ConsentScannerAPIError(
            "Consent Management audit summary has an invalid steps object."
        )

    results = {}

    for step_number in step_numbers:
        try:
            step_number = int(step_number)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid scanner step number: {step_number}") from exc

        if not 1 <= step_number <= 13:
            raise ValueError(f"Scanner step must be between 1 and 13: {step_number}")

        step_key = f"step{step_number}"
        step_id = f"STEP-{step_number:02d}"
        summary_item = summary_steps.get(step_key) or {}
        summary_status = str(summary_item.get("status") or "PENDING").upper()

        # Avoid unnecessary API calls for steps not yet completed.
        if summary_status != "COMPLETED":
            results[step_id] = {
                "status": summary_status,
                "result": {},
            }
            continue

        step_url = (
            f"{base_url}/api/audits/consent/result/"
            f"{safe_audit_id}/step/{step_number}/"
        )
        step_payload = _get_json(step_url, timeout=timeout)

        if step_payload.get("success") is not True:
            raise ConsentScannerAPIError(
                f"Consent Management returned an unsuccessful response for {step_id}."
            )

        result = step_payload.get("result") or {}
        if not isinstance(result, dict):
            raise ConsentScannerAPIError(
                f"Consent Management returned an invalid result for {step_id}."
            )

        results[step_id] = {
            "status": str(step_payload.get("status") or summary_status).upper(),
            "result": result,
        }

        # STEP-01's ordinary endpoint deliberately omits the potentially
        # large collection_points array. Fetch its paginated public findings
        # separately so B29/B31 can use the actual detected records.
        if step_number == 1:
            results[step_id]["result"]["findings"] = _fetch_step1_findings(
                base_url,
                safe_audit_id,
                timeout=timeout,
            )

    return {
        "public_audit_id": public_audit_id,
        "audit": summary.get("audit") or {},
        "steps": results,
    }
