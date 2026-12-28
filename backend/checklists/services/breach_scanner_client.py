
"""Client for fetching completed technical scan results from Breach Management."""

from urllib.parse import quote

import requests
from django.conf import settings


DEFAULT_TIMEOUT = (5, 45)


class BreachScannerAPIError(Exception):
    """Raised when Breach Management results cannot be retrieved or validated."""


def fetch_breach_scanner_results(public_audit_id, timeout=DEFAULT_TIMEOUT):
    if not isinstance(public_audit_id, str) or not public_audit_id.strip():
        raise ValueError("public_audit_id is required.")

    public_audit_id = public_audit_id.strip()

    base_url = getattr(settings, "BREACH_MANAGEMENT_URL", "").rstrip("/")
    if not base_url:
        raise BreachScannerAPIError(
            "BREACH_MANAGEMENT_URL is not configured."
        )

    url = (
        f"{base_url}/api/scanner/webscan/"
        f"{quote(public_audit_id, safe='')}/"
    )

    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise BreachScannerAPIError(
            f"Unable to fetch Breach Management scan: {exc}"
        ) from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise BreachScannerAPIError(
            "Breach Management returned invalid JSON."
        ) from exc

    if not isinstance(payload, dict):
        raise BreachScannerAPIError(
            "Breach Management returned an unexpected response format."
        )

    if payload.get("success") is not True:
        raise BreachScannerAPIError(
            payload.get("message")
            or "Breach Management did not confirm a successful response."
        )

    returned_audit_id = str(payload.get("public_audit_id") or "").strip()
    if returned_audit_id != public_audit_id:
        raise BreachScannerAPIError(
            "Breach Management returned data for a different audit."
        )

    scan_status = str(payload.get("status") or "").strip().upper()
    if scan_status != "COMPLETED":
        raise BreachScannerAPIError(
            f"Breach scan is not completed. Current status: "
            f"{scan_status or 'UNKNOWN'}."
        )

    scanners = payload.get("scanners")
    if not isinstance(scanners, list):
        raise BreachScannerAPIError(
            "Breach Management response does not contain a valid scanners list."
        )

    valid_scanners = []
    for scanner in scanners:
        if not isinstance(scanner, dict):
            continue

        scanner_key = scanner.get("scanner")
        if not isinstance(scanner_key, str) or not scanner_key.strip():
            continue

        valid_scanners.append(scanner)

    if not valid_scanners:
        raise BreachScannerAPIError(
            "Breach Management returned no usable scanner records."
        )

    # Keep the complete original response. The rule engine needs the
    # top-level scanners list and the complete technical evidence.
    return payload
