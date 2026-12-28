
"""DPACOMPASS rules for mapping Breach Management technical evidence to SubChecks."""

import logging
import re

from django.db import transaction

from audits.models import AuditorSubCheckResponse
from checklists.models import SubCheck


logger = logging.getLogger(__name__)


SUPPORTED_CHECKLIST_CODES = {"F2", "F18", "F27"}

FAILED_SCANNER_STATUSES = {
    "ERROR",
    "FAILED",
    "TIMEOUT",
    "TIMED_OUT",
    "SKIPPED",
    "NOT_RUN",
    "NOT_EXECUTED",
    "PENDING",
    "RUNNING",
}

MAX_EVIDENCE_ITEMS = 100
MAX_ISSUES = 50


# ---------------------------------------------------------
# Utility functions
# ---------------------------------------------------------

def _bounded(value):
    """Limit the size of JSON evidence stored in the database."""

    if isinstance(value, dict):
        return {
            str(key): _bounded(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [
            _bounded(item)
            for item in value[:MAX_EVIDENCE_ITEMS]
        ]

    if isinstance(value, str):
        return value[:5000]

    if isinstance(value, (int, float, bool)) or value is None:
        return value

    return str(value)[:1000]


def _validate_breach_response(audit, scanner_data):
    """
    Validate the complete Breach Management response before processing.
    """

    if not isinstance(scanner_data, dict):
        raise TypeError(
            "Breach Management response must be a dictionary."
        )

    if scanner_data.get("success") is not True:
        raise ValueError(
            "Breach Management returned an unsuccessful response."
        )

    response_audit_id = scanner_data.get("public_audit_id")

    if response_audit_id != audit.public_audit_id:
        raise ValueError(
            "Breach Management public_audit_id does not match "
            "the DPACOMPASS audit."
        )

    root_status = str(
        scanner_data.get("status") or ""
    ).strip().upper()

    if root_status != "COMPLETED":
        raise ValueError(
            f"Breach Management scan is not completed. "
            f"Current status: {root_status or 'UNKNOWN'}."
        )

    if not isinstance(scanner_data.get("scanners"), list):
        raise ValueError(
            "Invalid Breach Management response: "
            "scanners must be a list."
        )


def _scanner_card(scanner_data, scanner_key):
    """Find a scanner object in the top-level scanners list."""

    for item in scanner_data.get("scanners", []):
        if (
            isinstance(item, dict)
            and item.get("scanner") == scanner_key
        ):
            return item

    return None


def _resolve_path(scanner_data, path):
    """
    Resolve a JSON path configured in SubCheck.response_mapping.

    Supported example:

    scanners[scanner='https_check'].findings.https_supported

    Also supports scanner-level fields such as:

    scanners[scanner='https_check'].assessment
    scanners[scanner='https_check'].issues
    """

    if not isinstance(path, str) or not path.strip():
        return None

    match = re.match(
        r"""^scanners\[scanner=['"]([^'"]+)['"]\]\.(.+)$""",
        path.strip(),
    )

    if not match:
        return None

    scanner_key = match.group(1)
    remaining_path = match.group(2)

    current = _scanner_card(
        scanner_data,
        scanner_key,
    )

    if current is None:
        return None

    for part in remaining_path.split("."):

        if not isinstance(current, dict):
            return None

        if part not in current:
            return None

        current = current[part]

    return current


def _has_value(value):
    """
    False and zero are valid observed values.

    Empty lists and dictionaries require supporting evidence.
    """

    if value is None:
        return False

    if isinstance(value, (list, dict, str)) and len(value) == 0:
        return False

    return True


# ---------------------------------------------------------
# Scanner validation
# ---------------------------------------------------------

def _scanner_is_usable(scanner_card):
    """
    Check whether a scanner returned usable technical findings.

    Scanner PASS, FAIL and WARNING are accepted as technical
    outcomes. They are not DPACOMPASS compliance decisions.
    """

    if not isinstance(scanner_card, dict):
        return False, "Scanner record was not found."

    scanner_status = str(
        scanner_card.get("status") or ""
    ).strip().upper()

    if not scanner_status:
        return False, "Scanner status is missing."

    if scanner_status in FAILED_SCANNER_STATUSES:
        return False, (
            f"Scanner did not complete successfully "
            f"(status: {scanner_status})."
        )

    findings = scanner_card.get("findings")

    if not isinstance(findings, dict) or not findings:
        return False, "Scanner findings are missing."

    return True, "Scanner returned technical findings."


# ---------------------------------------------------------
# SubCheck evaluation
# ---------------------------------------------------------

def evaluate_breach_subcheck(subcheck, scanner_data):
    """
    Evaluate one automated SubCheck using its database mapping.

    This function collects technical evidence only.

    It does not determine DPDP legal compliance or decide
    whether a personal-data breach has occurred.
    """

    if str(subcheck.evaluation_mode).upper() != "AUTOMATED":
        return None

    checklist = subcheck.checklist

    checklist_code = str(
        checklist.code or ""
    ).upper()

    if checklist_code not in SUPPORTED_CHECKLIST_CODES:
        return None

    mapping = subcheck.response_mapping

    if not isinstance(mapping, dict):
        return {
            "subcheck_id": subcheck.pk,
            "subcheck_name": subcheck.name,
            "checklist_code": checklist_code,
            "status": "NOT_EVALUATED",
            "comment": (
                "SubCheck response_mapping is not configured."
            ),
            "breach_evidence": {},
        }

    scanner_key = str(
        mapping.get("scanner_step") or ""
    ).strip()

    primary_path = mapping.get("json_path")

    if not scanner_key or not primary_path:
        return {
            "subcheck_id": subcheck.pk,
            "subcheck_name": subcheck.name,
            "checklist_code": checklist_code,
            "status": "NOT_EVALUATED",
            "comment": (
                "SubCheck response_mapping is missing "
                "scanner_step or json_path."
            ),
            "breach_evidence": {},
        }

    # Make sure the configured JSON path belongs to the
    # same scanner specified in scanner_step.
    path_match = re.match(
        r"""^scanners\[scanner=['"]([^'"]+)['"]\]\..+$""",
        str(primary_path).strip(),
    )

    if not path_match or path_match.group(1) != scanner_key:
        return {
            "subcheck_id": subcheck.pk,
            "subcheck_name": subcheck.name,
            "checklist_code": checklist_code,
            "status": "NOT_EVALUATED",
            "comment": (
                "Configured json_path does not match "
                "the scanner_step."
            ),
            "breach_evidence": {},
        }

    scanner_card = _scanner_card(
        scanner_data,
        scanner_key,
    )

    usable, validation_message = _scanner_is_usable(
        scanner_card
    )

    # Extract primary technical evidence.
    observed_value = _resolve_path(
        scanner_data,
        primary_path,
    )

    # Extract supporting evidence.
    related_evidence = {}

    related_keys = mapping.get("related_keys") or []

    if not isinstance(related_keys, list):
        related_keys = []

    for related_path in related_keys:

        if not isinstance(related_path, str):
            continue

        related_value = _resolve_path(
            scanner_data,
            related_path,
        )

        if related_value is not None:
            related_evidence[related_path] = _bounded(
                related_value
            )

    related_value_available = any(
        _has_value(value)
        for value in related_evidence.values()
    )

    primary_value_available = _has_value(
        observed_value
    )

    # Example:
    # cookies = []
    # cookie_count = 0
    #
    # An empty cookies list is valid evidence when
    # supporting evidence confirms that zero cookies
    # were detected.
    evidence_available = (
        primary_value_available
        or (
            observed_value is not None
            and related_value_available
        )
    )

    # Determine whether evidence is available for review.
    # This is NOT a compliance verdict.
    if not usable:

        status_value = "NOT_EVALUATED"
        comment = validation_message

    elif not evidence_available:

        status_value = "NOT_EVALUATED"

        comment = (
            "Scanner completed but did not return sufficient "
            "technical evidence for this SubCheck. "
            "No compliance conclusion has been made."
        )

    else:

        status_value = "PARTIAL"

        comment = (
            f"Technical evidence was collected from {scanner_key}. "
            "The evidence is available for auditor verification. "
            "The automated scan alone does not establish DPDP "
            "legal compliance or confirm a personal-data breach."
        )

    # Collect scanner metadata.
    scanner_status = (
        str(scanner_card.get("status") or "").upper()
        if scanner_card
        else "UNKNOWN"
    )

    scanner_findings = (
        scanner_card.get("findings", {})
        if scanner_card
        else {}
    )

    scanner_issues = (
        scanner_card.get("issues", [])
        if scanner_card
        else []
    )

    if not isinstance(scanner_issues, list):
        scanner_issues = []

    scanner_errors = scanner_findings.get(
        "errors",
        []
    )

    if not isinstance(scanner_errors, list):
        scanner_errors = [str(scanner_errors)]

    # Prepare evidence for AuditorSubCheckResponse.
    evidence = {
        "source": "BREACH_MANAGEMENT",

        "public_audit_id": scanner_data.get(
            "public_audit_id"
        ),

        "target_url": scanner_data.get(
            "target_url"
        ),

        "scanner_key": scanner_key,

        "scanner_status": scanner_status,

        "result_key": mapping.get(
            "result_key"
        ),

        "json_path": primary_path,

        "observed_value": _bounded(
            observed_value
        ),

        "related_evidence": related_evidence,

        "issues": _bounded(
            scanner_issues[:MAX_ISSUES]
        ),

        "errors": _bounded(
            scanner_errors[:MAX_ISSUES]
        ),

        # Retained as technical scanner metadata only.
        # These values are NOT used as DPACOMPASS verdicts.
        "scanner_conclusion": (
            scanner_card.get("conclusion")
            if scanner_card
            else None
        ),

        "scanner_assessment": (
            scanner_card.get("assessment")
            if scanner_card
            else None
        ),

        "mapping_rule": mapping.get(
            "mapping_rule"
        ),

        "evidence_available": evidence_available,
    }

    return {
        "subcheck_id": subcheck.pk,
        "subcheck_name": subcheck.name,
        "checklist_code": checklist_code,
        "status": status_value,
        "comment": comment,
        "breach_evidence": _bounded(evidence),
    }


# ---------------------------------------------------------
# Evaluate all applicable automated SubChecks
# ---------------------------------------------------------

def evaluate_breach_automated_subchecks(audit, scanner_data):
    """
    Fetch applicable automated SubChecks from the database
    and evaluate them using their response_mapping.
    """

    _validate_breach_response(
        audit,
        scanner_data,
    )

    subchecks = (
        SubCheck.objects
        .select_related(
            "checklist",
            "checklist__domain",
            "source_module",
        )
        .filter(
            evaluation_mode="AUTOMATED",
            checklist__status="published",
            checklist__domain__is_active=True,
            checklist__application_types=audit.application.type,
            checklist__code__in=SUPPORTED_CHECKLIST_CODES,
        )
        .order_by(
            "checklist__code",
            "id",
        )
        .distinct()
    )

    results = []

    for subcheck in subchecks:

        result = evaluate_breach_subcheck(
            subcheck=subcheck,
            scanner_data=scanner_data,
        )

        if result is not None:
            results.append(result)

    return results


# ---------------------------------------------------------
# Save results into AuditorSubCheckResponse
# ---------------------------------------------------------

def save_breach_automated_subcheck_results(audit, scanner_data):
    """
    Save Breach Management technical evidence into
    AuditorSubCheckResponse.

    New responses:
        Status = REVIEW or NOT_EVALUATED.

    Existing responses:
        Preserve auditor status and comment.
        Update only breach_evidence.

    Consent Management evidence remains untouched.
    """

    auditor = getattr(
        audit,
        "auditor",
        None,
    )

    if auditor is None:
        raise ValueError(
            "An auditor must be assigned before Breach "
            "SubCheck results can be saved."
        )

    evaluated_results = evaluate_breach_automated_subchecks(
        audit=audit,
        scanner_data=scanner_data,
    )

    created_count = 0
    updated_evidence_count = 0

    saved_results = []

    with transaction.atomic():

        for result in evaluated_results:

            response, created = (
                AuditorSubCheckResponse.objects.get_or_create(
                    audit=audit,

                    sub_check_id=result["subcheck_id"],

                    defaults={
                        "auditor": auditor,
                        "status": result["status"],
                        "comment": result["comment"],
                        "breach_evidence": result["breach_evidence"],
                    },
                )
            )

            if created:

                created_count += 1

            else:

                # Preserve existing auditor decisions,
                # comments and Consent Management evidence.
                response.breach_evidence = (
                    result["breach_evidence"]
                )

                response.save(
                    update_fields=[
                        "breach_evidence",
                        "updated_at",
                    ]
                )

                updated_evidence_count += 1

            saved_results.append({
                **result,
                "created": created,
                "stored_status": response.status,
            })

    return {
        "public_audit_id": audit.public_audit_id,

        "evaluated_count": len(evaluated_results),

        "created_count": created_count,

        "updated_evidence_count": updated_evidence_count,

        "results": saved_results,
    }
