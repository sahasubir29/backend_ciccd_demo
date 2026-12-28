"""Deterministic rules for Consent Management-backed DPACOMPASS SubChecks.

This module belongs to DPACOMPASS. It consumes the normalized response returned
by ``consent_scanner_client.fetch_consent_scanner_steps`` and does not run a
crawler, scanner, or modify Consent Management.

The rules are deliberately conservative:
* evidence discovery is not treated as proof of legal compliance;
* missing/incomplete scanner data is not treated as a failed control;
* only B5 and B22 make a notice-presence/timing determination;
* auditor responses already stored for an audit/SubCheck are never overwritten.

Public functions:
    evaluate_automated_subchecks(scanner_data, subchecks=None)
    save_automated_subcheck_results(audit, scanner_data)
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any


# Database values used by AuditorSubCheckResponse.
COMPLIANCE = "COMPLIANCE"
NON_COMPLIANCE = "NON_COMPLIANCE"
PARTIAL = "PARTIAL"
REVIEW = "REVIEW"
NOT_EVALUATED = "NOT_EVALUATED"
NOT_APPLICABLE = "NOT_APPLICABLE"

# The evidence JSON is intentionally bounded. STEP-01 findings can be large;
# store aggregate counts and a representative sample rather than copying an
# entire crawler result into every SubCheck response row.
MAX_STORED_EVIDENCE_RECORDS = 200

# The eleven SubChecks are identified by their checklist code, not database
# primary keys, website names, or a fixed number of scanner records.
AUTOMATED_SUBCHECK_RULES = {
    "B4": "form_evidence",
    "B5": "notice_presence",
    "B7": "processing_inventory",
    "B17": "processing_inventory",
    "B22": "notice_timing",
    "B23": "processing_inventory",
    "B29": "personal_data_inventory",
    "B30": "storage_inventory",
    "B31": "aadhaar_detection",
    "B32": "pre_consent_storage_inventory",
    "B34": "notice_form_evidence",
}

REQUIRED_STEPS_BY_CHECKLIST = {
    "B4": (4,),
    "B5": (2,),
    "B7": (5,),
    "B17": (5,),
    "B22": (2,),
    "B23": (5,),
    "B29": (1,),
    "B30": (13,),
    "B31": (1,),
    "B32": (7, 13),
    "B34": (4,),
}


def _step(scanner_data: dict, number: int) -> dict:
    """Return one normalized step object, or an empty object."""
    steps = scanner_data.get("steps") or {}
    value = steps.get(f"STEP-{number:02d}") or {}
    return value if isinstance(value, dict) else {}


def _step_result(scanner_data: dict, number: int) -> dict:
    result = _step(scanner_data, number).get("result") or {}
    if not isinstance(result, dict):
        return {}

    # Some Consent Management steps historically wrap the payload in
    # step_XX, while newer results expose fields at the top level.
    wrapper = result.get(f"step_{number:02d}")
    if isinstance(wrapper, dict):
        return wrapper
    return result


def _step_completed(scanner_data: dict, number: int) -> bool:
    return str(_step(scanner_data, number).get("status") or "").upper() == "COMPLETED"


def _records(value: Any) -> list[dict]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _step4_forms(scanner_data: dict) -> list[dict]:
    return _records(_step_result(scanner_data, 4).get("forms"))


def _step4_evidence(scanner_data: dict) -> list[dict]:
    """Flatten evidence items while retaining their parent form metadata."""
    flattened = []
    for form in _step4_forms(scanner_data):
        evidence_block = form.get("evidence") or {}
        items = _records(evidence_block.get("items")) if isinstance(evidence_block, dict) else []
        for item in items:
            flattened.append({
                "form_action": (form.get("form") or {}).get("action")
                if isinstance(form.get("form"), dict) else None,
                "form_method": (form.get("form") or {}).get("method")
                if isinstance(form.get("form"), dict) else None,
                "form_status": form.get("status"),
                **item,
            })
    return flattened


def _step5_activities(scanner_data: dict) -> list[dict]:
    return _records(_step_result(scanner_data, 5).get("processing_activities"))


def _step13_records(scanner_data: dict) -> list[dict]:
    return _records(_step_result(scanner_data, 13).get("records"))


def _step7_controls(scanner_data: dict) -> list[dict]:
    result = _step_result(scanner_data, 7)
    # STEP-07 currently exposes controls; retain compatibility with an
    # alternate results key if the scanner contract evolves.
    return _records(result.get("controls") or result.get("results"))


def _step1_findings(scanner_data: dict) -> list[dict]:
    return _records(_step_result(scanner_data, 1).get("findings"))


def _step1_summary(scanner_data: dict) -> dict:
    result = _step_result(scanner_data, 1)
    summary = result.get("summary") or {}
    return summary if isinstance(summary, dict) else {}


def _compact_records(records: list[dict], limit: int = MAX_STORED_EVIDENCE_RECORDS) -> dict:
    """Return bounded evidence records plus honest truncation metadata."""
    safe_records = deepcopy(records[:limit])
    return {
        "record_count": len(records),
        "records": safe_records,
        "records_stored": len(safe_records),
        "records_truncated": len(records) > len(safe_records),
    }


def _result(checklist_code: str, status: str, comment: str, step_numbers: tuple[int, ...],
            evidence: dict | None = None) -> dict:
    return {
        "checklist_code": checklist_code,
        "status": status,
        "comment": comment,
        "consent_evidence": {
            "source": "CONSENT_MANAGEMENT",
            "steps": [f"STEP-{number:02d}" for number in step_numbers],
            **(evidence or {}),
        },
    }


def _evaluate_notice_presence(scanner_data: dict, checklist_code: str) -> dict:
    step_number = 2
    if not _step_completed(scanner_data, step_number):
        return _result(checklist_code, NOT_EVALUATED,
                       "STEP-02 is not completed; notice presence could not be evaluated.", (2,))

    result = _step_result(scanner_data, 2)
    notice_results = result.get("notice_results")
    if not isinstance(notice_results, list):
        return _result(checklist_code, REVIEW,
                       "STEP-02 completed but notice_results is missing or has an unexpected format.", (2,))
    if not notice_results:
        return _result(checklist_code, NOT_EVALUATED,
                       "No personal-data collection fields were returned for notice evaluation.", (2,),
                       {"notice_record_count": 0})

    valid = [item for item in notice_results if isinstance(item, dict)]
    values = [item.get("notice_found") for item in valid]
    found = sum(value is True for value in values)
    not_found = sum(value is False for value in values)
    unknown = len(values) - found - not_found

    if not valid or unknown:
        status = REVIEW
        comment = "Some notice records are missing a definitive notice_found value; auditor review is required."
    elif found == len(valid):
        status = COMPLIANCE
        comment = "The scanner detected a notice for every returned personal-data collection field. Notice content adequacy is not assessed by this rule."
    elif not_found == len(valid):
        status = NON_COMPLIANCE
        comment = "The scanner did not detect a notice for any of the returned personal-data collection fields."
    else:
        status = PARTIAL
        comment = "The scanner detected notices for some, but not all, returned personal-data collection fields."

    evidence_records = [item for item in valid]
    return _result(checklist_code, status, comment, (2,), {
        "notice_record_count": len(valid),
        "notice_found_count": found,
        "notice_not_found_count": not_found,
        "notice_unknown_count": unknown,
        **_compact_records(evidence_records),
    })


def _position_bucket(value: Any) -> str:
    normalized = str(value or "").strip().upper().replace("-", "_").replace(" ", "_")
    if normalized in {"BEFORE", "AT"}:
        return "PASS"
    if normalized in {"AFTER", "NOT_FOUND", "MISSING", "ABSENT"}:
        return "FAIL"
    return "UNKNOWN"


def _evaluate_notice_timing(scanner_data: dict) -> dict:
    code = "B22"
    if not _step_completed(scanner_data, 2):
        return _result(code, NOT_EVALUATED,
                       "STEP-02 is not completed; notice timing could not be evaluated.", (2,))

    notice_results = _step_result(scanner_data, 2).get("notice_results")
    if not isinstance(notice_results, list):
        return _result(code, REVIEW,
                       "STEP-02 completed but notice_results is missing or has an unexpected format.", (2,))
    if not notice_results:
        return _result(code, NOT_EVALUATED,
                       "No personal-data collection fields were returned for notice-timing evaluation.", (2,),
                       {"notice_record_count": 0})

    buckets = []
    for item in _records(notice_results):
        if item.get("notice_found") is False:
            buckets.append("FAIL")
        elif item.get("notice_found") is True:
            buckets.append(_position_bucket(item.get("position")))
        else:
            buckets.append("UNKNOWN")

    passed = buckets.count("PASS")
    failed = buckets.count("FAIL")
    unknown = buckets.count("UNKNOWN")
    if passed and failed:
        status = PARTIAL
        comment = "Notice timing is acceptable for some fields but not for others."
    elif failed and not passed and not unknown:
        status = NON_COMPLIANCE
        comment = "At least one returned field has no detected notice or a notice detected after collection."
    elif passed == len(buckets) and buckets:
        status = COMPLIANCE
        comment = "The scanner reports a notice before or at collection for every returned field."
    else:
        status = REVIEW
        comment = "Notice timing is unknown or incomplete for one or more returned fields; auditor review is required."

    return _result(code, status, comment, (2,), {
        "notice_record_count": len(buckets),
        "before_or_at_count": passed,
        "after_or_missing_count": failed,
        "unknown_timing_count": unknown,
        **_compact_records(_records(notice_results)),
    })


def _evidence_only(scanner_data: dict, checklist_code: str, step_number: int,
                   records: list[dict], description: str) -> dict:
    if not _step_completed(scanner_data, step_number):
        return _result(checklist_code, NOT_EVALUATED,
                       f"{description} Scanner step STEP-{step_number:02d} is not completed.",
                       (step_number,))
    if records:
        status = REVIEW
        comment = f"The scanner returned {len(records)} evidence record(s). These are provided for auditor verification and do not independently establish compliance."
    else:
        status = NOT_EVALUATED
        comment = "The scanner step completed but returned no relevant evidence records; this does not prove that the control is absent or compliant."
    return _result(checklist_code, status, comment, (step_number,), _compact_records(records))


def _evaluate_form_evidence(scanner_data: dict, checklist_code: str) -> dict:
    return _evidence_only(scanner_data, checklist_code, 4, _step4_evidence(scanner_data),
                          "Consent-form evidence.")


def _evaluate_processing_inventory(scanner_data: dict, checklist_code: str) -> dict:
    return _evidence_only(scanner_data, checklist_code, 5, _step5_activities(scanner_data),
                          "Processing-activity inventory.")


def _evaluate_personal_data_inventory(scanner_data: dict) -> dict:
    code = "B29"
    if not _step_completed(scanner_data, 1):
        return _result(code, NOT_EVALUATED, "STEP-01 is not completed; personal-data collection points could not be retrieved.", (1,))
    findings = _step1_findings(scanner_data)
    summary = _step1_summary(scanner_data)
    compact = _step_result(scanner_data, 1).get("personal_data_summary") or {}
    compact = compact if isinstance(compact, dict) else {}
    count = compact.get("total_collection_points")
    if count is None:
        count = len(findings)
    evidence = {
        "personal_data_summary": deepcopy(compact),
        "scanner_summary": deepcopy(summary),
        "finding_count_returned": len(findings),
        **_compact_records(findings),
    }
    if findings or (isinstance(count, int) and count > 0):
        return _result(code, REVIEW, "The scanner detected personal-data collection points. Review the detected fields and collection locations; detection alone is not a compliance verdict.", (1,), evidence)
    return _result(code, NOT_EVALUATED, "No personal-data collection-point findings were returned. This does not establish that the application collects no personal data.", (1,), evidence)


def _walk_values(value: Any):
    if isinstance(value, dict):
        for key, child in value.items():
            yield str(key), child
            yield from _walk_values(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_values(child)


def _explicitly_mentions_aadhaar(record: dict) -> bool:
    """Only match explicit Aadhaar/UIDAI labels, not generic ID fields."""
    terms = ("aadhaar", "aadhar", "uidai")
    for key, value in _walk_values(record):
        if key.lower() in {"category", "name", "label", "field_name", "classification", "data_type", "personal_data_type", "reason"}:
            text = str(value or "").lower()
            if any(term in text for term in terms):
                return True
    return False


def _evaluate_aadhaar_detection(scanner_data: dict) -> dict:
    code = "B31"
    if not _step_completed(scanner_data, 1):
        return _result(code, NOT_EVALUATED, "STEP-01 is not completed; explicit Aadhaar identification could not be checked.", (1,))
    findings = _step1_findings(scanner_data)
    matches = [item for item in findings if _explicitly_mentions_aadhaar(item)]
    if matches:
        return _result(
            code,
            REVIEW,
            "The scanner explicitly labelled Aadhaar/UIDAI-related data in its findings. Verify the field and collection purpose manually; this detection is not a legal conclusion.",
            (1,),
            {
                "findings_examined": len(findings),
                "aadhaar_matches": len(matches),
                "aadhaar_evidence": _compact_records(matches),
            },
        )
    return _result(
        code,
        NOT_EVALUATED,
        "The returned findings do not explicitly identify Aadhaar/UIDAI. The scanner result is not proof that Aadhaar is not collected.",
        (1,),
        {
            "findings_examined": len(findings),
            "aadhaar_matches": 0,
            "findings_sample": _compact_records(findings),
        },
    )


def _evaluate_storage_inventory(scanner_data: dict) -> dict:
    return _evidence_only(scanner_data, "B30", 13, _step13_records(scanner_data),
                          "Cookie and browser-storage inventory.")


def _evaluate_pre_consent_storage_inventory(scanner_data: dict) -> dict:
    code = "B32"
    required = (7, 13)
    missing = [number for number in required if not _step_completed(scanner_data, number)]
    if missing:
        return _result(code, NOT_EVALUATED,
                       "Required scanner step(s) are not completed: " + ", ".join(f"STEP-{n:02d}" for n in missing) + ".",
                       required)
    records = _step13_records(scanner_data)
    controls = _step7_controls(scanner_data)
    if records or controls:
        status = REVIEW
        comment = "Cookie/storage records and/or consent-control evidence were detected. The available inventory does not establish whether non-essential storage was blocked before consent; auditor verification is required."
    else:
        status = NOT_EVALUATED
        comment = "The completed scanner steps returned no relevant cookie/storage or control records. This does not establish pre-consent blocking."
    return _result(code, status, comment, required, {
        "storage_record_count": len(records),
        "consent_control_count": len(controls),
        "storage_records": _compact_records(records),
        "consent_controls": _compact_records(controls),
    })


def _evaluate_notice_form_evidence(scanner_data: dict) -> dict:
    code = "B34"
    return _evidence_only(scanner_data, code, 4, _step4_evidence(scanner_data),
                          "Notice/form sample evidence.")


_RULE_FUNCTIONS = {
    "form_evidence": _evaluate_form_evidence,
    "notice_presence": _evaluate_notice_presence,
    "processing_inventory": _evaluate_processing_inventory,
    "notice_timing": _evaluate_notice_timing,
    "personal_data_inventory": _evaluate_personal_data_inventory,
    "storage_inventory": _evaluate_storage_inventory,
    "aadhaar_detection": _evaluate_aadhaar_detection,
    "pre_consent_storage_inventory": _evaluate_pre_consent_storage_inventory,
    "notice_form_evidence": _evaluate_notice_form_evidence,
}


def evaluate_one_automated_subcheck(checklist_code: str, scanner_data: dict) -> dict:
    """Evaluate one of the eleven registered checklist codes."""
    code = str(checklist_code or "").strip().upper()
    rule_name = AUTOMATED_SUBCHECK_RULES.get(code)
    if not rule_name:
        raise ValueError(f"No automated SubCheck rule is registered for {code!r}.")
    evaluator = _RULE_FUNCTIONS[rule_name]
    if code == "B34":
        return evaluator(scanner_data)
    if code in {"B4", "B5", "B7", "B17", "B23"}:
        return evaluator(scanner_data, code)
    return evaluator(scanner_data)


def evaluate_automated_subchecks(scanner_data: dict, subchecks=None) -> list[dict]:
    """Evaluate all configured automated SubChecks or a supplied SubCheck set.

    ``subchecks`` may be a queryset/list of SubCheck model instances. If omitted,
    this function evaluates all eleven registered rule codes once, useful for
    deterministic unit testing without a database.
    """
    if not isinstance(scanner_data, dict):
        raise TypeError("scanner_data must be a dictionary returned by the scanner client.")

    if subchecks is None:
        return [evaluate_one_automated_subcheck(code, scanner_data)
                for code in AUTOMATED_SUBCHECK_RULES]

    results = []
    for subcheck in subchecks:
        if getattr(subcheck, "evaluation_mode", None) != "AUTOMATED":
            continue
        checklist = getattr(subcheck, "checklist", None)
        code = getattr(checklist, "code", None)
        if str(code or "").upper() not in AUTOMATED_SUBCHECK_RULES:
            continue
        evaluated = evaluate_one_automated_subcheck(code, scanner_data)
        evaluated["subcheck_id"] = subcheck.pk
        evaluated["subcheck_name"] = subcheck.name
        evaluated["response_mapping"] = deepcopy(getattr(subcheck, "response_mapping", None))
        results.append(evaluated)
    return results


def save_automated_subcheck_results(audit, scanner_data: dict) -> dict:
    """Create missing automated response rows without overwriting existing ones.

    Existing rows may contain auditor decisions. Because the current response
    model has no separate scanner-status/override fields, the safe behavior is
    to preserve every existing row on re-run.
    """
    from django.db import transaction
    from audits.models import AuditorSubCheckResponse
    from checklists.models import SubCheck

    auditor = getattr(audit, "auditor", None)
    if auditor is None:
        raise ValueError("An auditor must be assigned to the audit before automated SubChecks can be saved.")

    subchecks = list(
        SubCheck.objects.select_related("checklist", "source_module")
        .filter(
            evaluation_mode="AUTOMATED",
            source_module__code="CONSENT",
            source_module__is_active=True,
            checklist__status="published",
            checklist__domain__is_active=True,
            checklist__application_types=audit.application.type,
            checklist__code__in=AUTOMATED_SUBCHECK_RULES.keys(),
        )
        .order_by("checklist__code", "id")
        .distinct()
    )

    evaluated_results = evaluate_automated_subchecks(scanner_data, subchecks)
    created_count = 0
    preserved_count = 0
    saved_results = []

    status_map = {
        "COMPLIANCE": COMPLIANCE,
        "NON_COMPLIANCE": NON_COMPLIANCE,
        "PARTIAL": PARTIAL,
        "REVIEW": REVIEW,
        "NOT_EVALUATED": NOT_EVALUATED,
        "NOT_APPLICABLE": NOT_APPLICABLE,
    }

    with transaction.atomic():
        for result in evaluated_results:
            subcheck_id = result["subcheck_id"]
            response, created = AuditorSubCheckResponse.objects.get_or_create(
                audit=audit,
                sub_check_id=subcheck_id,
                defaults={
                    "auditor": auditor,
                    "status": status_map[result["status"]],
                    "comment": result["comment"],
                    "consent_evidence": [result["consent_evidence"]],
                },
            )
            if created:
                created_count += 1
            else:
                # Never overwrite an existing row: it may already be an
                # auditor override, and the schema cannot distinguish origins.
                preserved_count += 1

            saved_results.append({
                **result,
                "created": created,
                "stored_status": response.status,
            })

    return {
        "public_audit_id": audit.public_audit_id,
        "evaluated_count": len(evaluated_results),
        "created_count": created_count,
        "preserved_existing_count": preserved_count,
        "results": saved_results,
    }
