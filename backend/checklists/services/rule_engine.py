# checklists/services/rule_engine.py
"""
DPACOMPASS - Generic DPDP Evidence-Driven Rule Engine V5

Purpose
-------
Evaluate the DPDP checklist against the standardized Consolidated Audit JSON.

Design principles
-----------------
1. The checklist (Excel) is the source of truth for checklist items.
2. The Consolidated Audit JSON is the source of truth for automated evidence.
3. No website/domain is hard-coded.
4. Detailed evidence has precedence over aggregate summaries.
4a. Evidence availability, negative evidence, and missing rule coverage are distinguished.
5. Missing evidence is NOT the same as a failed control.
6. Automated evidence is never used to prove an internal-only control.
7. No compliance score is calculated.
8. The engine is deterministic; no LLM is required.
9. The same engine can be used for localhost, government sites, private sites,
   staging sites, etc., provided the Consolidated Audit JSON structure is used.
10. Optional internal_evidence can be supplied by the manual-audit workflow.

Primary public API
------------------
    evaluate_audit(consolidated_data, checklist_rows, internal_evidence=None)
    evaluate_all_excel_checklists(...)
    evaluate_excel_checklist(...)

Expected checklist row keys
---------------------------
    checklist_no
    checklist_code
    compliance_area
    dpdp_clause
    question
    level
    evidence_to_check

Expected automated JSON areas
-----------------------------
    consent_management.steps[]
    scanner_results[]

The engine intentionally tolerates missing/extra fields so that scanner
versions can evolve without breaking the rule engine.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from copy import deepcopy
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# STATUS CONSTANTS
# ---------------------------------------------------------------------------

PASS = "PASS"
FAIL = "FAIL"
PARTIAL_COMPLIANCE = "PARTIAL_COMPLIANCE"
NOT_EVALUATED = "NOT_EVALUATED"
NOT_APPLICABLE = "NOT_APPLICABLE"


# ---------------------------------------------------------------------------
# EVALUATION REASON CODES
# ---------------------------------------------------------------------------

EVIDENCE_OBSERVED = "EVIDENCE_OBSERVED"
EVIDENCE_CONTRADICTS_REQUIREMENT = "EVIDENCE_CONTRADICTS_REQUIREMENT"
PARTIAL_AUTOMATED_EVIDENCE = "PARTIAL_AUTOMATED_EVIDENCE"
EVIDENCE_UNAVAILABLE = "EVIDENCE_UNAVAILABLE"
INTERNAL_EVIDENCE_REQUIRED = "INTERNAL_EVIDENCE_REQUIRED"
NOT_APPLICABLE_TO_OBSERVED_FLOW = "NOT_APPLICABLE_TO_OBSERVED_FLOW"
EVIDENCE_CONFLICT = "EVIDENCE_CONFLICT"
RULE_NOT_DEFINED = "RULE_NOT_DEFINED"

# Evaluation modes are metadata only; they do not change compliance status.
EVAL_AUTOMATED = "AUTOMATED"
EVAL_HYBRID = "HYBRID"
EVAL_INTERNAL = "INTERNAL"


# ---------------------------------------------------------------------------
# TEXT / JSON HELPERS
# ---------------------------------------------------------------------------

def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        try:
            return json.dumps(value, ensure_ascii=False)
        except Exception:
            return str(value)
    return str(value)


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", _text(value)).strip().lower()


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return _norm(value) in {"true", "yes", "1", "pass", "passed", "present", "found"}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _first_non_empty(*values: Any) -> Any:
    for value in values:
        if value not in (None, "", [], {}):
            return value
    return None


def _walk(value: Any, path: Tuple[str, ...] = ()) -> Iterable[Tuple[Tuple[str, ...], Any]]:
    """Yield every node in a JSON-like structure with its path."""
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _walk(child, path + (str(key),))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk(child, path + (str(index),))


def _contains_any(text: str, patterns: Sequence[str]) -> bool:
    t = _norm(text)
    return any(p.lower() in t for p in patterns)


def _regex_any(text: str, patterns: Sequence[str]) -> List[str]:
    t = _text(text)
    matched = []
    for pattern in patterns:
        try:
            if re.search(pattern, t, re.IGNORECASE):
                matched.append(pattern)
        except re.error:
            if pattern.lower() in t.lower():
                matched.append(pattern)
    return matched


def _unique_strings(values: Iterable[Any]) -> List[str]:
    out = []
    seen = set()
    for value in values:
        s = _text(value).strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out


# ---------------------------------------------------------------------------
# RESULT BUILDER
# ---------------------------------------------------------------------------

def make_result(
    value: str,
    reason: str,
    evidence: Optional[List[Dict[str, Any]]] = None,
    confidence: Optional[float] = None,
    rule_name: Optional[str] = None,
    *,
    evaluation_type: str = "AUTOMATED",
    evaluation_reason: str = EVIDENCE_OBSERVED,
    evidence_scope: Optional[str] = None,
    discrepancies: Optional[List[Dict[str, Any]]] = None,
    evaluation_mode: Optional[str] = None,
    evidence_basis: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "value": value,
        "reason": reason,
        "evidence": evidence or [],
        "confidence": confidence,
        "rule_name": rule_name,
        "evaluation_type": evaluation_type,
        "evaluation_reason": evaluation_reason,
        "evaluation_mode": evaluation_mode or (EVAL_INTERNAL if evaluation_type == "INTERNAL" else EVAL_AUTOMATED),
        "evidence_scope": evidence_scope,
        "evidence_basis": evidence_basis,
        "discrepancies": discrepancies or [],
    }


# ---------------------------------------------------------------------------
# CONSOLIDATED JSON ACCESSOR
# ---------------------------------------------------------------------------

class EvidenceAdapter:
    """
    Normalizes the Consolidated Audit JSON without changing its source data.

    The adapter is deliberately tolerant: it searches the standardized
    consent_management.steps[] and scanner_results[] structures but does not
    assume a particular target URL.
    """

    def __init__(
        self,
        data: Optional[Dict[str, Any]],
        internal_evidence: Optional[Dict[str, Any]] = None,
    ):
        self.data = data if isinstance(data, dict) else {}
        self.internal = internal_evidence if isinstance(internal_evidence, dict) else {}

    # ----- top-level -------------------------------------------------------

    def steps(self) -> List[Dict[str, Any]]:
        cm = self.data.get("consent_management", {})
        steps = cm.get("steps", []) if isinstance(cm, dict) else []
        return steps if isinstance(steps, list) else []

    def step(self, step_id: str) -> Optional[Dict[str, Any]]:
        wanted = _norm(step_id).upper()
        for step in self.steps():
            if _norm(step.get("step_id")).upper() == wanted:
                return step
        return None

    def step_result(self, step_id: str) -> Optional[Dict[str, Any]]:
        step = self.step(step_id)
        if not step:
            return None
        result = step.get("result", {})
        return result if isinstance(result, dict) else {}

    def scanners(self) -> List[Dict[str, Any]]:
        scanners = self.data.get("scanner_results", [])
        return scanners if isinstance(scanners, list) else []

    def scanner(self, scanner_key: str) -> Optional[Dict[str, Any]]:
        wanted = _norm(scanner_key)
        for scanner in self.scanners():
            info = scanner.get("scanner", {})
            if not isinstance(info, dict):
                continue
            if _norm(info.get("scanner_key")) == wanted:
                return scanner
        return None

    def scanner_result(self, scanner_key: str) -> Optional[Dict[str, Any]]:
        scanner = self.scanner(scanner_key)
        if not scanner:
            return None
        result = scanner.get("result", {})
        return result if isinstance(result, dict) else {}

    def scanner_findings(self, scanner_key: str) -> Optional[Dict[str, Any]]:
        result = self.scanner_result(scanner_key)
        if result is None:
            return None
        findings = result.get("findings", result)
        return findings if isinstance(findings, dict) else {}

    # ----- generic recursive evidence -------------------------------------

    def all_values(self, *key_names: str) -> List[Any]:
        wanted = {_norm(k) for k in key_names}
        values = []
        for path, value in _walk(self.data):
            if path and _norm(path[-1]) in wanted:
                values.append(value)
        return values

    def all_text(self) -> str:
        parts = []
        for _, value in _walk(self.data):
            if isinstance(value, str):
                parts.append(value)
        return "\n".join(parts)

    # ----- STEP-01 ---------------------------------------------------------

    def collection_points(self) -> List[Dict[str, Any]]:
        result = self.step_result("STEP-01") or {}
        candidates = []

        def collect(value: Any):
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        # A collection point normally contains classification,
                        # field/form/page information or collection_point_type.
                        if (
                            "collection_point_type" in item
                            or "classification" in item
                            or "field" in item
                            or "form" in item
                        ):
                            candidates.append(item)
                        collect(item)
            elif isinstance(value, dict):
                for child in value.values():
                    collect(child)

        collect(result)

        # De-duplicate by stable JSON representation.
        unique = []
        seen = set()
        for item in candidates:
            try:
                key = json.dumps(item, sort_keys=True, ensure_ascii=False)
            except Exception:
                key = repr(item)
            if key not in seen:
                seen.add(key)
                unique.append(item)
        return unique

    def personal_data_collection_count(self) -> Optional[int]:
        result = self.step_result("STEP-01")
        if not result:
            return None
        summary = result.get("summary", {})
        if isinstance(summary, dict):
            for key in (
                "personal_data_collection_points",
                "total_collection_points",
            ):
                if _is_number(summary.get(key)):
                    return int(summary[key])
        points = self.collection_points()
        return len(points) if points else None

    # ----- STEP-02 ---------------------------------------------------------

    def notice_items(self) -> List[Dict[str, Any]]:
        result = self.step_result("STEP-02") or {}
        items = []

        # Common structures: forms[].fields[], collection_points[],
        # notice_candidates[], notices[].
        def collect(value: Any):
            if isinstance(value, dict):
                # A notice candidate/item usually has notice text, notice,
                # timing, language, selector, or candidate_type.
                if (
                    any(k in value for k in (
                        "notice_text", "notice", "notice_url",
                        "candidate_type", "timing", "timing_verified"
                    ))
                    and (
                        "timing" in value
                        or "notice_text" in value
                        or "candidate_type" in value
                    )
                ):
                    items.append(value)
                for child in value.values():
                    collect(child)
            elif isinstance(value, list):
                for child in value:
                    collect(child)

        collect(result)

        unique = []
        seen = set()
        for item in items:
            try:
                key = json.dumps(item, sort_keys=True, ensure_ascii=False)
            except Exception:
                key = repr(item)
            if key not in seen:
                seen.add(key)
                unique.append(item)
        return unique

    def notice_texts(self) -> List[str]:
        values = []
        for item in self.notice_items():
            for key in ("notice_text", "text", "value", "summary"):
                if key in item and isinstance(item[key], str):
                    values.append(item[key])
            notice = item.get("notice")
            if isinstance(notice, dict):
                for key in ("text", "value"):
                    if isinstance(notice.get(key), str):
                        values.append(notice[key])

        # Also inspect evidence_items from STEP-02.
        result = self.step_result("STEP-02") or {}
        for path, value in _walk(result):
            if path and _norm(path[-1]) in {
                "notice_text", "notice", "text"
            } and isinstance(value, str):
                if len(value.strip()) >= 3:
                    values.append(value)

        return _unique_strings(values)

    def notice_urls(self) -> List[str]:
        urls = []
        result = self.step_result("STEP-02") or {}
        for path, value in _walk(result):
            if path and _norm(path[-1]) in {
                "notice_url", "privacy_policy_url", "url"
            } and isinstance(value, str):
                if value.startswith(("http://", "https://")):
                    urls.append(value)
        return _unique_strings(urls)

    def notice_details(self) -> List[Dict[str, Any]]:
        return self.notice_items()

    def notice_summary(self) -> Dict[str, Any]:
        result = self.step_result("STEP-02") or {}
        summary = result.get("summary", {})
        return summary if isinstance(summary, dict) else {}

    # ----- site-wide textual evidence -------------------------------------

    def textual_sources(self) -> List[Dict[str, Any]]:
        """
        Extract likely human-readable site evidence from the consolidated JSON.
        This is generic and does not assume a target domain.
        """
        sources = []
        for path, value in _walk(self.data):
            if not isinstance(value, str) or len(value.strip()) < 20:
                continue
            key = _norm(path[-1]) if path else ""
            if key in {
                "notice_text", "privacy_policy_text", "page_text",
                "body_text", "visible_text", "content", "text",
                "description", "value", "summary"
            }:
                sources.append({
                    "path": ".".join(path),
                    "text": value,
                })
        return sources

    def privacy_policy_evidence(self) -> Dict[str, Any]:
        findings = self.scanner_findings("privacy_policy_check")
        result = self.scanner_result("privacy_policy_check")

        evidence = {}
        if isinstance(findings, dict):
            evidence.update(findings)
        if isinstance(result, dict):
            evidence.setdefault("scanner_result", result)

        texts = []
        for source in self.textual_sources():
            if "privacy" in _norm(source["path"]) or "policy" in _norm(source["path"]):
                texts.append(source["text"])

        evidence["texts"] = _unique_strings(texts)
        return evidence

    # ----- STEP-05 ---------------------------------------------------------

    def processing_activities(self) -> List[Dict[str, Any]]:
        result = self.step_result("STEP-05") or {}
        activities = []

        def collect(value: Any):
            if isinstance(value, dict):
                # Flexible identification of processing activity records.
                if any(k in value for k in (
                    "consent_dependent", "processing_activity",
                    "activity", "consent_prompt"
                )):
                    activities.append(value)
                for child in value.values():
                    collect(child)
            elif isinstance(value, list):
                for child in value:
                    collect(child)

        collect(result)
        return activities

    # ----- STEP-07 ---------------------------------------------------------

    def consent_controls(self) -> Dict[str, Any]:
        return self.step_result("STEP-07") or {}

    # ----- STEP-11 ---------------------------------------------------------

    def preference_management(self) -> Dict[str, Any]:
        return self.step_result("STEP-11") or {}

    # ----- STEP-13 ---------------------------------------------------------

    def storage_records(self) -> List[Dict[str, Any]]:
        result = self.step_result("STEP-13") or {}
        records = result.get("records", [])
        if isinstance(records, list):
            return [r for r in records if isinstance(r, dict)]
        return []

    # ----- internal evidence -----------------------------------------------

    def internal_for(self, checklist_code: str) -> Any:
        if checklist_code in self.internal:
            return self.internal[checklist_code]
        return None


# ---------------------------------------------------------------------------
# EVIDENCE CAPABILITY DETECTION
# ---------------------------------------------------------------------------

def _step_available(adapter: EvidenceAdapter, step_id: str) -> bool:
    return adapter.step(step_id) is not None


def _scanner_available(adapter: EvidenceAdapter, scanner_key: str) -> bool:
    return adapter.scanner(scanner_key) is not None


def evidence_capabilities(adapter: EvidenceAdapter) -> Dict[str, bool]:
    """
    High-level capabilities exposed by the current JSON.

    These are capabilities, not compliance results.
    """
    return {
        "collection": _step_available(adapter, "STEP-01"),
        "notice": _step_available(adapter, "STEP-02"),
        "visual_evidence": _step_available(adapter, "STEP-04"),
        "processing": _step_available(adapter, "STEP-05"),
        "optional_consent": _step_available(adapter, "STEP-07"),
        "preference_management": _step_available(adapter, "STEP-11"),
        "storage_before_consent": _step_available(adapter, "STEP-13"),
        "https": _scanner_available(adapter, "https_check"),
        "tls": _scanner_available(adapter, "tls_check"),
        "security_headers": _scanner_available(adapter, "security_headers_check"),
        "cookie_scanner": _scanner_available(adapter, "cookie_security_check"),
        "privacy_policy": _scanner_available(adapter, "privacy_policy_check"),
    }


# ---------------------------------------------------------------------------
# COMMON TEXT PATTERNS
# ---------------------------------------------------------------------------

PURPOSE_PATTERNS = [
    r"\bpurpose\b",
    r"\bfor the purpose of\b",
    r"\bused for\b",
    r"\buse of your\b",
    r"\bwe use\b",
    r"\bwhy we collect\b",
    r"\bto provide\b",
    r"\bto process\b",
    r"\bfor providing\b",
    r"\bservice delivery\b",
]

WITHDRAWAL_PATTERNS = [
    r"\bwithdraw\b",
    r"\bwithdrawal\b",
    r"\brevoke\b",
    r"\brevocation\b",
    r"\bwithdraw consent\b",
    r"\bwithdrawal of consent\b",
    r"\bconsent can be withdrawn\b",
]

RIGHTS_PATTERNS = [
    r"\byour rights\b",
    r"\bright to access\b",
    r"\bright to correction\b",
    r"\bright to erasure\b",
    r"\bright to delete\b",
    r"\bdata principal rights\b",
    r"\bexercise your rights\b",
    r"\baccess your data\b",
    r"\bcorrect your data\b",
]

COMPLAINT_PATTERNS = [
    r"\bcomplaint\b",
    r"\bgrievance\b",
    r"\bgrievance officer\b",
    r"\bdata protection board\b",
    r"\bboard\b.*\bcomplaint\b",
    r"\blodge a complaint\b",
]

CONTACT_PATTERNS = [
    r"\bcontact us\b",
    r"\bcontact\b",
    r"\bdpo\b",
    r"\bdata protection officer\b",
    r"\bprivacy officer\b",
    r"\bauthorized representative\b",
    r"\bemail\b",
    r"\bphone\b",
    r"\btel\b",
    r"\bmailto:\b",
]

RETENTION_PATTERNS = [
    r"\bretention\b",
    r"\bretain\b",
    r"\bretained\b",
    r"\bdelete\b.*\bafter\b",
    r"\berase\b.*\bwhen\b",
]

SHARING_PATTERNS = [
    r"\bshare\b",
    r"\bthird part(?:y|ies)\b",
    r"\bprocessor\b",
    r"\bservice provider\b",
    r"\bdisclos(?:e|ure)\b",
]

SECURITY_PATTERNS = [
    r"\bsecurity\b",
    r"\bencryption\b",
    r"\bprotect\b",
    r"\bsafeguard\b",
    r"\baccess control\b",
]

CHILD_PATTERNS = [
    r"\bchild\b",
    r"\bchildren\b",
    r"\bminor\b",
    r"\bparental consent\b",
    r"\bguardian\b",
    r"\bage verification\b",
]


# ---------------------------------------------------------------------------
# TEXT EVIDENCE COLLECTION
# ---------------------------------------------------------------------------

def _all_relevant_notice_text(adapter: EvidenceAdapter) -> str:
    parts = list(adapter.notice_texts())

    # Include site-wide privacy/policy text when present.
    policy = adapter.privacy_policy_evidence()
    parts.extend(policy.get("texts", []))

    # Include textual sources for site-wide checks.
    parts.extend(source["text"] for source in adapter.textual_sources())

    return "\n".join(_unique_strings(parts))


def _notice_match(
    adapter: EvidenceAdapter,
    patterns: Sequence[str],
) -> Tuple[bool, List[str]]:
    text = _all_relevant_notice_text(adapter)
    matched = _regex_any(text, patterns)
    return bool(matched), matched


# ---------------------------------------------------------------------------
# DETAILED STEP-02 TIMING
# ---------------------------------------------------------------------------

def _extract_timing_observations(adapter: EvidenceAdapter) -> List[Dict[str, Any]]:
    observations = []

    for item in adapter.notice_details():
        timing = item.get("timing")
        if isinstance(timing, dict):
            observations.append({
                "timing": timing.get("timing"),
                "relationship": timing.get("relationship"),
                "timing_verified": timing.get("timing_verified"),
                "visible": timing.get("visible"),
                "notice_dom_position": timing.get("notice_dom_position"),
                "collection_dom_position": timing.get("collection_dom_position"),
                "associated_with_collection_point": timing.get(
                    "associated_with_collection_point"
                ),
                "confidence": timing.get("confidence"),
            })

        # Some scanner versions put timing directly on the notice candidate.
        elif any(k in item for k in (
            "timing", "relationship", "timing_verified"
        )):
            observations.append({
                "timing": item.get("timing"),
                "relationship": item.get("relationship"),
                "timing_verified": item.get("timing_verified"),
                "visible": item.get("visible"),
                "notice_dom_position": item.get("notice_dom_position"),
                "collection_dom_position": item.get("collection_dom_position"),
                "associated_with_collection_point": item.get(
                    "associated_with_collection_point"
                ),
                "confidence": item.get("confidence"),
            })

    # De-duplicate.
    unique = []
    seen = set()
    for item in observations:
        key = json.dumps(item, sort_keys=True, default=str)
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def _timing_status(adapter: EvidenceAdapter) -> Dict[str, Any]:
    """
    Returns the strongest deterministic timing assessment.

    Precedence:
        explicit detailed timing > summary counters > step status
    """
    observations = _extract_timing_observations(adapter)

    before = 0
    at = 0
    after = 0
    unknown = 0
    verified = 0

    for obs in observations:
        relation = _norm(
            obs.get("relationship") or obs.get("timing")
        )
        if relation in {"before", "before_collection", "prior", "pre"}:
            before += 1
        elif relation in {"at", "at_collection", "same_time"}:
            at += 1
        elif relation in {"after", "after_collection", "post"}:
            after += 1
        else:
            unknown += 1

        if _truthy(obs.get("timing_verified")):
            verified += 1

    if observations:
        if after == len(observations):
            status = FAIL
        elif (before + at) == len(observations):
            status = PASS
        elif after > 0 and (before + at) > 0:
            status = PARTIAL_COMPLIANCE
        elif unknown == len(observations):
            status = NOT_EVALUATED
        else:
            status = PARTIAL_COMPLIANCE

        return {
            "status": status,
            "source": "detailed_STEP-02",
            "observations": observations,
            "before": before,
            "at": at,
            "after": after,
            "unknown": unknown,
            "verified": verified,
        }

    summary = adapter.notice_summary()
    total = _safe_int(summary.get("total_collection_points"))
    failed = _safe_int(summary.get("collection_points_with_failed_timing"))
    sufficient = _safe_int(
        summary.get("collection_points_with_sufficient_evidence")
    )
    insufficient = _safe_int(
        summary.get("collection_points_with_insufficient_evidence")
    )

    if total > 0 and failed == total:
        status = FAIL
    elif total > 0 and sufficient == total:
        status = PASS
    elif failed > 0 and (sufficient > 0 or insufficient > 0):
        status = PARTIAL_COMPLIANCE
    else:
        status = NOT_EVALUATED

    return {
        "status": status,
        "source": "STEP-02_summary",
        "total_collection_points": total,
        "failed_timing": failed,
        "sufficient": sufficient,
        "insufficient": insufficient,
    }


# ---------------------------------------------------------------------------
# STANDARD RULES
# ---------------------------------------------------------------------------

def rule_notice_timing(adapter: EvidenceAdapter) -> Dict[str, Any]:
    if not adapter.step("STEP-02"):
        return make_result(
            NOT_EVALUATED,
            "STEP-02 notice evidence is unavailable.",
            rule_name="NOTICE_TIMING",
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evidence_scope="NOTICE",
        )

    timing = _timing_status(adapter)

    return make_result(
        timing["status"],
        {
            PASS: "Detailed notice evidence establishes that the notice was available before or at the identified collection point.",
            FAIL: "Detailed notice evidence establishes that the notice appeared after the identified collection point.",
            PARTIAL_COMPLIANCE: "Notice timing was compliant for some observations but not for all observations.",
            NOT_EVALUATED: "Notice evidence exists, but deterministic timing could not be established.",
        }[timing["status"]],
        evidence=[{
            "source": timing.get("source"),
            "timing_assessment": timing,
        }],
        confidence=0.96 if timing["status"] in {PASS, FAIL} else 0.80,
        rule_name="NOTICE_TIMING",
        evaluation_reason=(
            EVIDENCE_CONTRADICTS_REQUIREMENT if timing["status"] == FAIL
            else EVIDENCE_OBSERVED if timing["status"] == PASS
            else PARTIAL_AUTOMATED_EVIDENCE if timing["status"] == PARTIAL_COMPLIANCE
            else EVIDENCE_UNAVAILABLE
        ),
        evidence_scope="NOTICE",
    )


def rule_notice_existence(adapter: EvidenceAdapter) -> Dict[str, Any]:
    texts = adapter.notice_texts()
    summary = adapter.notice_summary()
    notices = _safe_int(summary.get("notices_found"))

    if texts or notices > 0:
        return make_result(
            PASS,
            "A privacy/consent notice was detected in the rendered audit evidence.",
            evidence=[{
                "notice_texts_found": len(texts),
                "notices_found_in_summary": notices,
                "notice_urls": adapter.notice_urls(),
            }],
            confidence=0.96,
            rule_name="NOTICE_EXISTENCE",
            evidence_scope="NOTICE",
        )

    if adapter.step("STEP-02"):
        return make_result(
            FAIL,
            "STEP-02 was executed but no privacy/consent notice was detected.",
            evidence=[{"step": "STEP-02", "summary": summary}],
            confidence=0.92,
            rule_name="NOTICE_EXISTENCE",
            evaluation_reason=EVIDENCE_CONTRADICTS_REQUIREMENT,
            evidence_scope="NOTICE",
        )

    return make_result(
        NOT_EVALUATED,
        "No notice evidence is available.",
        rule_name="NOTICE_EXISTENCE",
        evaluation_reason=EVIDENCE_UNAVAILABLE,
        evidence_scope="NOTICE",
    )


def rule_purpose_disclosure(adapter: EvidenceAdapter) -> Dict[str, Any]:
    result = adapter.step_result("STEP-02") or {}
    positive = 0
    missing = 0
    observations = []

    # First use structured relevance/purpose evidence.
    for path, value in _walk(result):
        key = _norm(path[-1]) if path else ""
        if key in {"purpose_language", "purpose_relevance", "purpose_available"}:
            if isinstance(value, bool):
                if value:
                    positive += 1
                else:
                    missing += 1

    # Explicit purpose matches in structured relevance.
    for path, value in _walk(result):
        if path and _norm(path[-1]) in {
            "matched_purpose_terms", "purpose_matches"
        }:
            if isinstance(value, list):
                if value:
                    positive += 1
                else:
                    missing += 1

    # If no structured flags, inspect notice/policy text.
    if positive == 0 and missing == 0:
        text = _all_relevant_notice_text(adapter)
        matches = _regex_any(text, PURPOSE_PATTERNS)
        if matches:
            positive = 1
        elif text:
            missing = 1

    evidence = [{
        "structured_purpose_positive": positive,
        "structured_purpose_missing": missing,
        "notice_text_sources": len(adapter.notice_texts()),
    }]

    if positive > 0 and missing == 0:
        return make_result(
            PASS,
            "Purpose-related evidence was found for the available notice evidence.",
            evidence=evidence,
            confidence=0.88,
            rule_name="PURPOSE_DISCLOSURE",
            evidence_scope="NOTICE",
        )

    if positive > 0 and missing > 0:
        return make_result(
            PARTIAL_COMPLIANCE,
            "Purpose evidence is present for some evaluated notice/collection observations but missing for others.",
            evidence=evidence,
            confidence=0.82,
            rule_name="PURPOSE_DISCLOSURE",
            evaluation_reason=PARTIAL_AUTOMATED_EVIDENCE,
            evidence_scope="NOTICE",
        )

    if missing > 0:
        return make_result(
            FAIL,
            "Relevant notice evidence was evaluated, but no sufficient purpose disclosure was identified.",
            evidence=evidence,
            confidence=0.86,
            rule_name="PURPOSE_DISCLOSURE",
            evaluation_reason=EVIDENCE_CONTRADICTS_REQUIREMENT,
            evidence_scope="NOTICE",
        )

    return make_result(
        NOT_EVALUATED,
        "Purpose disclosure could not be evaluated because relevant notice/policy evidence is unavailable.",
        evidence=evidence,
        rule_name="PURPOSE_DISCLOSURE",
        evaluation_reason=EVIDENCE_UNAVAILABLE,
        evidence_scope="NOTICE",
    )


def rule_notice_content(
    adapter: EvidenceAdapter,
    patterns: Sequence[str],
    rule_name: str,
    label: str,
) -> Dict[str, Any]:
    if not adapter.step("STEP-02") and not adapter.textual_sources():
        return make_result(
            NOT_EVALUATED,
            f"{label} evidence is unavailable.",
            rule_name=rule_name,
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evidence_scope="NOTICE",
        )

    matched, matches = _notice_match(adapter, patterns)
    evidence = [{
        "matched": matched,
        "patterns_matched": matches,
        "notice_text_sources": len(adapter.notice_texts()),
        "privacy_policy_sources": len(adapter.privacy_policy_evidence().get("texts", [])),
    }]

    if matched:
        return make_result(
            PASS,
            f"{label} evidence was identified in the available notice/privacy-policy/site evidence.",
            evidence=evidence,
            confidence=0.84,
            rule_name=rule_name,
            evidence_scope="NOTICE",
        )

    return make_result(
        FAIL,
        f"The available notice/privacy-policy/site evidence does not contain identifiable {label.lower()} language.",
        evidence=evidence,
        confidence=0.82,
        rule_name=rule_name,
        evaluation_reason=EVIDENCE_CONTRADICTS_REQUIREMENT,
        evidence_scope="NOTICE",
    )


def rule_localization(adapter: EvidenceAdapter) -> Dict[str, Any]:
    result = adapter.step_result("STEP-02") or {}
    languages = []

    for path, value in _walk(result):
        if path and _norm(path[-1]) in {
            "language", "language_code", "consent_language"
        }:
            if isinstance(value, str) and value.strip():
                languages.append(value.strip())

    languages = _unique_strings(languages)

    if not languages:
        return make_result(
            NOT_EVALUATED,
            "Language evidence is unavailable.",
            rule_name="NOTICE_LOCALIZATION",
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evidence_scope="NOTICE",
        )

    # Presence of one language cannot prove that the full statutory language
    # availability requirement is met. It only establishes what was observed.
    return make_result(
        PARTIAL_COMPLIANCE,
        "The crawler identified the language(s) used in the observed notice, but availability of all required language options cannot be established from this automated evidence alone.",
        evidence=[{"observed_languages": languages}],
        confidence=0.90,
        rule_name="NOTICE_LOCALIZATION",
        evaluation_reason=PARTIAL_AUTOMATED_EVIDENCE,
        evidence_scope="NOTICE",
    )


def rule_authorized_contact(adapter: EvidenceAdapter) -> Dict[str, Any]:
    # Search notice, privacy policy, site-wide text, and contact/DPO URLs.
    # A generic word such as "email" or "contact" alone is not enough; the
    # evidence must contain a recognizable contact mechanism or responsible
    # person indicator.
    text = _all_relevant_notice_text(adapter)
    strong_patterns = [
        r"\bcontact us\b",
        r"\bdata protection officer\b",
        r"\bprivacy officer\b",
        r"\bdpo\b",
        r"\bauthorized representative\b",
        r"\bgrievance officer\b",
        r'mailto:[^\s<>]+',
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
        r"\btel(?:ephone)?\s*[:.-]",
        r"\bphone\s*(?:number|no\.?|:)\b",
    ]
    matches = _regex_any(text, strong_patterns)

    urls = adapter.notice_urls()
    url_contact = [
        u for u in urls
        if any(token in _norm(u) for token in (
            "contact", "dpo", "grievance"
        ))
    ]

    evidence = [{
        "strong_contact_matches": matches,
        "candidate_contact_urls": url_contact,
        "text_sources_evaluated": len(adapter.textual_sources()),
    }]

    if matches or url_contact:
        return make_result(
            PASS,
            "Recognizable contact or responsible-person evidence was found in the available site/notice evidence.",
            evidence=evidence,
            confidence=0.84,
            rule_name="AUTHORIZED_CONTACT",
            evidence_scope="SITE_WIDE",
        )

    if adapter.step("STEP-02") or adapter.textual_sources():
        return make_result(
            FAIL,
            "The available notice/privacy-policy/site evidence was evaluated but no recognizable authorized contact or responsible-person information was found.",
            evidence=evidence,
            confidence=0.80,
            rule_name="AUTHORIZED_CONTACT",
            evaluation_reason=EVIDENCE_CONTRADICTS_REQUIREMENT,
            evidence_scope="SITE_WIDE",
        )

    return make_result(
        NOT_EVALUATED,
        "Contact evidence is unavailable.",
        evidence=evidence,
        rule_name="AUTHORIZED_CONTACT",
        evaluation_reason=EVIDENCE_UNAVAILABLE,
        evidence_scope="SITE_WIDE",
    )


def rule_privacy_policy(adapter: EvidenceAdapter) -> Dict[str, Any]:
    findings = adapter.scanner_findings("privacy_policy_check")

    if findings is None and not adapter.privacy_policy_evidence().get("texts"):
        return make_result(
            NOT_EVALUATED,
            "Privacy-policy evidence is unavailable.",
            rule_name="PRIVACY_POLICY",
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evidence_scope="NOTICE",
        )

    found = None
    url = None

    if isinstance(findings, dict):
        for key in ("privacy_policy_found", "found", "exists"):
            if key in findings:
                found = findings[key]
                break
        url = _first_non_empty(
            findings.get("privacy_policy_url"),
            findings.get("url"),
        )

    texts = adapter.privacy_policy_evidence().get("texts", [])

    if found is True or texts:
        return make_result(
            PARTIAL_COMPLIANCE,
            "A privacy policy was detected, but automated evidence does not establish every content, approval, version-control, and periodic-review requirement.",
            evidence=[{
                "privacy_policy_found": True,
                "privacy_policy_url": url,
                "policy_text_sources": len(texts),
            }],
            confidence=0.92,
            rule_name="PRIVACY_POLICY",
            evaluation_reason=PARTIAL_AUTOMATED_EVIDENCE,
            evidence_scope="NOTICE",
        )

    if found is False:
        return make_result(
            FAIL,
            "The privacy-policy scanner reports that a privacy policy was not found.",
            evidence=[{
                "privacy_policy_found": False,
                "privacy_policy_url": url,
            }],
            confidence=0.96,
            rule_name="PRIVACY_POLICY",
            evaluation_reason=EVIDENCE_CONTRADICTS_REQUIREMENT,
            evidence_scope="NOTICE",
        )

    return make_result(
        NOT_EVALUATED,
        "Privacy-policy presence could not be determined.",
        evidence=[{"privacy_policy_found": found, "privacy_policy_url": url}],
        rule_name="PRIVACY_POLICY",
        evaluation_reason=EVIDENCE_UNAVAILABLE,
        evidence_scope="NOTICE",
    )


def rule_withdrawal(adapter: EvidenceAdapter) -> Dict[str, Any]:
    pref = adapter.preference_management()
    interface_found = pref.get("interface_found")

    matched, matches = _notice_match(adapter, WITHDRAWAL_PATTERNS)

    evidence = [{
        "interface_found": interface_found,
        "notice_withdrawal_matches": matches,
        "preference_management": pref,
    }]

    if interface_found is True and matched:
        return make_result(
            PARTIAL_COMPLIANCE,
            "Withdrawal/preference-management evidence was detected, but comparable ease of withdrawal versus giving consent is not established by the automated crawl.",
            evidence=evidence,
            confidence=0.80,
            rule_name="WITHDRAWAL_MECHANISM",
            evaluation_reason=PARTIAL_AUTOMATED_EVIDENCE,
            evidence_scope="PREFERENCE",
        )

    if interface_found is False and matched:
        return make_result(
            PARTIAL_COMPLIANCE,
            "Withdrawal language was detected, but a functioning preference/withdrawal interface was not detected.",
            evidence=evidence,
            confidence=0.82,
            rule_name="WITHDRAWAL_MECHANISM",
            evaluation_reason=PARTIAL_AUTOMATED_EVIDENCE,
            evidence_scope="PREFERENCE",
        )

    if interface_found is False and not matched:
        # Absence of a preference interface is meaningful only when the
        # audited flow actually involves consent-dependent processing.
        processing = adapter.processing_activities()
        consent_count = sum(
            1 for item in processing
            if _truthy(item.get("consent_dependent"))
        )
        if consent_count > 0:
            return make_result(
                FAIL,
                "Consent-dependent processing was observed, but no withdrawal/preference mechanism or withdrawal language was identified in the available evidence.",
                evidence=evidence + [{"consent_dependent_activities": consent_count}],
                confidence=0.86,
                rule_name="WITHDRAWAL_MECHANISM",
                evaluation_reason=EVIDENCE_CONTRADICTS_REQUIREMENT,
                evidence_scope="PREFERENCE",
            )

        return make_result(
            NOT_EVALUATED,
            "A preference-management interface was not detected, but the automated evidence does not establish that the observed flow requires a withdrawal mechanism.",
            evidence=evidence,
            rule_name="WITHDRAWAL_MECHANISM",
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evidence_scope="PREFERENCE",
        )

    if matched:
        return make_result(
            PARTIAL_COMPLIANCE,
            "Withdrawal language was detected, but the operational withdrawal flow could not be fully verified.",
            evidence=evidence,
            confidence=0.76,
            rule_name="WITHDRAWAL_MECHANISM",
            evaluation_reason=PARTIAL_AUTOMATED_EVIDENCE,
            evidence_scope="PREFERENCE",
        )

    return make_result(
        NOT_EVALUATED,
        "Withdrawal evidence is insufficient.",
        evidence=evidence,
        rule_name="WITHDRAWAL_MECHANISM",
        evaluation_reason=EVIDENCE_UNAVAILABLE,
        evidence_scope="PREFERENCE",
    )


def rule_optional_consent(adapter: EvidenceAdapter) -> Dict[str, Any]:
    result = adapter.consent_controls()
    if not result:
        return make_result(
            NOT_EVALUATED,
            "STEP-07 optional-consent evidence is unavailable.",
            rule_name="OPTIONAL_CONSENT_PRESELECTION",
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evidence_scope="CONSENT_CONTROL",
        )

    controls = result.get("controls", [])
    if not isinstance(controls, list):
        controls = []

    checked = 0
    unchecked = 0
    unknown = 0

    for control in controls:
        if not isinstance(control, dict):
            continue
        state = _norm(
            _first_non_empty(
                control.get("checked"),
                control.get("selected"),
                control.get("value"),
                control.get("state"),
            )
        )
        if state in {"true", "checked", "selected", "on"}:
            checked += 1
        elif state in {"false", "unchecked", "unselected", "off"}:
            unchecked += 1
        else:
            unknown += 1

    if controls and checked > 0 and unchecked == 0 and unknown == 0:
        return make_result(
            FAIL,
            "Optional consent controls were detected as pre-selected.",
            evidence=[{"checked": checked, "unchecked": unchecked, "unknown": unknown}],
            confidence=0.95,
            rule_name="OPTIONAL_CONSENT_PRESELECTION",
            evaluation_reason=EVIDENCE_CONTRADICTS_REQUIREMENT,
            evidence_scope="CONSENT_CONTROL",
        )

    if controls and unchecked > 0 and checked == 0 and unknown == 0:
        return make_result(
            PASS,
            "Detected optional consent controls were not pre-selected.",
            evidence=[{"checked": checked, "unchecked": unchecked, "unknown": unknown}],
            confidence=0.94,
            rule_name="OPTIONAL_CONSENT_PRESELECTION",
            evidence_scope="CONSENT_CONTROL",
        )

    if controls:
        return make_result(
            PARTIAL_COMPLIANCE,
            "Optional consent controls were detected, but not all control states were determinable.",
            evidence=[{"checked": checked, "unchecked": unchecked, "unknown": unknown}],
            confidence=0.82,
            rule_name="OPTIONAL_CONSENT_PRESELECTION",
            evaluation_reason=PARTIAL_AUTOMATED_EVIDENCE,
            evidence_scope="CONSENT_CONTROL",
        )

    return make_result(
        NOT_EVALUATED,
        "STEP-07 contains no determinate optional-consent controls.",
        evidence=[{"controls": []}],
        rule_name="OPTIONAL_CONSENT_PRESELECTION",
        evaluation_reason=EVIDENCE_UNAVAILABLE,
        evidence_scope="CONSENT_CONTROL",
    )


def rule_cookie_storage(adapter: EvidenceAdapter) -> Dict[str, Any]:
    records = adapter.storage_records()

    if records:
        personal = 0
        unknown = 0
        consent_state = 0
        non_personal = 0

        for record in records:
            category = _norm(
                _first_non_empty(
                    record.get("classification"),
                    record.get("category"),
                    record.get("type"),
                    record.get("status"),
                )
            )
            if "personal" in category:
                personal += 1
            elif "unknown" in category:
                unknown += 1
            elif "consent" in category:
                consent_state += 1
            elif "non_personal" in category or "non-personal" in category:
                non_personal += 1

        if personal > 0:
            return make_result(
                FAIL,
                "Browser storage evidence shows personal-data-related records in the audited pre-consent storage evidence.",
                evidence=[{
                    "records": len(records),
                    "personal_data_related": personal,
                    "unknown": unknown,
                    "consent_state": consent_state,
                    "non_personal": non_personal,
                }],
                confidence=0.94,
                rule_name="PRECONSENT_STORAGE",
                evaluation_reason=EVIDENCE_CONTRADICTS_REQUIREMENT,
                evidence_scope="STORAGE",
            )

        if unknown > 0:
            return make_result(
                PARTIAL_COMPLIANCE,
                "Browser storage records were observed, but some records could not be deterministically classified.",
                evidence=[{
                    "records": len(records),
                    "personal_data_related": personal,
                    "unknown": unknown,
                    "consent_state": consent_state,
                    "non_personal": non_personal,
                }],
                confidence=0.82,
                rule_name="PRECONSENT_STORAGE",
                evaluation_reason=PARTIAL_AUTOMATED_EVIDENCE,
                evidence_scope="STORAGE",
            )

        return make_result(
            PASS,
            "Observed browser-storage records were classified as non-personal or consent-state records.",
            evidence=[{
                "records": len(records),
                "personal_data_related": personal,
                "unknown": unknown,
                "consent_state": consent_state,
                "non_personal": non_personal,
            }],
            confidence=0.88,
            rule_name="PRECONSENT_STORAGE",
            evidence_scope="STORAGE",
        )

    findings = adapter.scanner_findings("cookie_security_check")
    if findings is not None:
        return make_result(
            NOT_EVALUATED,
            "Cookie scanner evidence exists, but standalone cookie evidence does not establish browser-storage state before consent.",
            evidence=[{"scanner": "cookie_security_check", "findings": findings}],
            rule_name="PRECONSENT_STORAGE",
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evidence_scope="STORAGE",
        )

    return make_result(
        NOT_EVALUATED,
        "No browser-storage evidence is available.",
        rule_name="PRECONSENT_STORAGE",
        evaluation_reason=EVIDENCE_UNAVAILABLE,
        evidence_scope="STORAGE",
    )


def rule_preference_management(adapter: EvidenceAdapter) -> Dict[str, Any]:
    result = adapter.preference_management()
    if not result:
        return make_result(
            NOT_EVALUATED,
            "STEP-11 preference-management evidence is unavailable.",
            rule_name="PREFERENCE_MANAGEMENT",
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evidence_scope="PREFERENCE",
        )

    interface_found = result.get("interface_found")
    categories = result.get("categories", [])
    known_states = _safe_int(result.get("known_states"))
    unknown_states = _safe_int(result.get("unknown_states"))

    if interface_found is True and unknown_states == 0:
        return make_result(
            PASS,
            "A preference-management interface was detected and its available category states were determinable.",
            evidence=[{
                "interface_found": True,
                "categories": categories,
                "known_states": known_states,
                "unknown_states": unknown_states,
            }],
            confidence=0.84,
            rule_name="PREFERENCE_MANAGEMENT",
            evidence_scope="PREFERENCE",
        )

    if interface_found is True:
        return make_result(
            PARTIAL_COMPLIANCE,
            "A preference-management interface was detected, but some preference states could not be determined.",
            evidence=[{
                "interface_found": True,
                "categories": categories,
                "known_states": known_states,
                "unknown_states": unknown_states,
            }],
            confidence=0.78,
            rule_name="PREFERENCE_MANAGEMENT",
            evaluation_reason=PARTIAL_AUTOMATED_EVIDENCE,
            evidence_scope="PREFERENCE",
        )

    return make_result(
        NOT_EVALUATED,
        "No preference-management interface was detected; the automated evidence does not by itself establish whether the application is required to provide one.",
        evidence=[{
            "interface_found": interface_found,
            "categories": categories,
            "known_states": known_states,
            "unknown_states": unknown_states,
        }],
        rule_name="PREFERENCE_MANAGEMENT",
        evaluation_reason=EVIDENCE_UNAVAILABLE,
        evidence_scope="PREFERENCE",
    )


def rule_https(adapter: EvidenceAdapter) -> Dict[str, Any]:
    findings = adapter.scanner_findings("https_check")
    if findings is None:
        return make_result(
            NOT_EVALUATED,
            "HTTPS scanner evidence is unavailable.",
            rule_name="HTTPS_ENFORCEMENT",
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evidence_scope="TECHNICAL",
        )

    enabled = _first_non_empty(
        findings.get("https_enforced"),
        findings.get("https_enabled"),
        findings.get("enforced"),
    )
    status = _norm(_first_non_empty(
        findings.get("status"),
        findings.get("grade"),
        adapter.scanner("https_check").get("status")
        if adapter.scanner("https_check") else None,
    ))

    if _truthy(enabled) or status in {"pass", "passed"}:
        return make_result(
            PASS,
            "The HTTPS scanner reports successful HTTPS enforcement.",
            evidence=[{"scanner": "https_check", "findings": findings}],
            confidence=0.98,
            rule_name="HTTPS_ENFORCEMENT",
            evidence_scope="TECHNICAL",
        )

    if status in {"fail", "failed"} or enabled is False:
        return make_result(
            FAIL,
            "The HTTPS scanner reports that HTTPS enforcement failed.",
            evidence=[{"scanner": "https_check", "findings": findings}],
            confidence=0.98,
            rule_name="HTTPS_ENFORCEMENT",
            evaluation_reason=EVIDENCE_CONTRADICTS_REQUIREMENT,
            evidence_scope="TECHNICAL",
        )

    return make_result(
        NOT_EVALUATED,
        "HTTPS evidence exists but does not contain a determinate enforcement result.",
        evidence=[{"scanner": "https_check", "findings": findings}],
        rule_name="HTTPS_ENFORCEMENT",
        evaluation_reason=EVIDENCE_UNAVAILABLE,
        evidence_scope="TECHNICAL",
    )


def rule_tls(adapter: EvidenceAdapter) -> Dict[str, Any]:
    findings = adapter.scanner_findings("tls_check")
    if findings is None:
        return make_result(
            NOT_EVALUATED,
            "TLS scanner evidence is unavailable.",
            rule_name="TLS",
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evidence_scope="TECHNICAL",
        )

    grade = _norm(findings.get("grade"))
    tls_version = _first_non_empty(
        findings.get("tls_version"),
        findings.get("protocol"),
    )
    errors = findings.get("errors", [])

    if tls_version and grade in {"pass", "passed"} and not errors:
        return make_result(
            PASS,
            "The TLS scanner reports a valid TLS configuration with no recorded scanner errors.",
            evidence=[{"scanner": "tls_check", "findings": findings}],
            confidence=0.98,
            rule_name="TLS",
            evidence_scope="TECHNICAL",
        )

    if grade in {"fail", "failed"} or errors:
        return make_result(
            FAIL,
            "The TLS scanner reports a failed configuration or scanner errors.",
            evidence=[{"scanner": "tls_check", "findings": findings}],
            confidence=0.96,
            rule_name="TLS",
            evaluation_reason=EVIDENCE_CONTRADICTS_REQUIREMENT,
            evidence_scope="TECHNICAL",
        )

    return make_result(
        NOT_EVALUATED,
        "TLS evidence is present but insufficient for a deterministic result.",
        evidence=[{"scanner": "tls_check", "findings": findings}],
        rule_name="TLS",
        evaluation_reason=EVIDENCE_UNAVAILABLE,
        evidence_scope="TECHNICAL",
    )


def rule_security_headers(adapter: EvidenceAdapter) -> Dict[str, Any]:
    findings = adapter.scanner_findings("security_headers_check")
    if findings is None:
        return make_result(
            NOT_EVALUATED,
            "Security-header scanner evidence is unavailable.",
            rule_name="SECURITY_HEADERS",
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evidence_scope="TECHNICAL",
        )

    missing = findings.get("missing", [])
    present = findings.get("present", [])
    status = _norm(
        _first_non_empty(
            findings.get("status"),
            findings.get("grade"),
        )
    )

    if status in {"pass", "passed"} and not missing:
        return make_result(
            PASS,
            "The security-header scanner reports no required missing headers.",
            evidence=[{"present": present, "missing": missing}],
            confidence=0.97,
            rule_name="SECURITY_HEADERS",
            evidence_scope="TECHNICAL",
        )

    if missing:
        return make_result(
            FAIL,
            "Required security headers were reported as missing by the technical scanner.",
            evidence=[{"present": present, "missing": missing}],
            confidence=0.97,
            rule_name="SECURITY_HEADERS",
            evaluation_reason=EVIDENCE_CONTRADICTS_REQUIREMENT,
            evidence_scope="TECHNICAL",
        )

    return make_result(
        NOT_EVALUATED,
        "Security-header evidence does not contain a determinate result.",
        evidence=[{"present": present, "missing": missing, "status": status}],
        rule_name="SECURITY_HEADERS",
        evaluation_reason=EVIDENCE_UNAVAILABLE,
        evidence_scope="TECHNICAL",
    )


def rule_data_minimization(adapter: EvidenceAdapter) -> Dict[str, Any]:
    count = adapter.personal_data_collection_count()
    points = adapter.collection_points()

    if count is None and not points:
        return make_result(
            NOT_EVALUATED,
            "Personal-data collection evidence is unavailable.",
            rule_name="DATA_MINIMIZATION",
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evidence_scope="COLLECTION",
        )

    # The crawler can identify what is collected, but necessity/lawful
    # purpose normally requires application/business evidence.
    return make_result(
        PARTIAL_COMPLIANCE,
        "The crawler identified personal-data collection points, but field necessity and lawful minimization cannot be established from field presence alone.",
        evidence=[{
            "observed_collection_points": count if count is not None else len(points),
            "collection_point_samples": points[:20],
        }],
        confidence=0.88,
        rule_name="DATA_MINIMIZATION",
        evaluation_reason=PARTIAL_AUTOMATED_EVIDENCE,
        evidence_scope="COLLECTION",
    )


def rule_consent_dependent_processing(adapter: EvidenceAdapter) -> Dict[str, Any]:
    activities = adapter.processing_activities()

    if not activities:
        result = adapter.step_result("STEP-05")
        if not result:
            return make_result(
                NOT_EVALUATED,
                "STEP-05 processing evidence is unavailable.",
                rule_name="CONSENT_DEPENDENT_PROCESSING",
                evaluation_reason=EVIDENCE_UNAVAILABLE,
                evidence_scope="PROCESSING",
            )
        return make_result(
            NOT_EVALUATED,
            "STEP-05 is present but no individual processing activities were available for deterministic evaluation.",
            evidence=[{"step": "STEP-05", "result_keys": list(result.keys())}],
            rule_name="CONSENT_DEPENDENT_PROCESSING",
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evidence_scope="PROCESSING",
        )

    consent = sum(1 for x in activities if _truthy(x.get("consent_dependent")))
    uncertain = sum(
        1 for x in activities
        if _norm(_first_non_empty(
            x.get("status"),
            x.get("classification"),
        )) in {"review", "uncertain"}
    )

    return make_result(
        PARTIAL_COMPLIANCE,
        "The automated processing analysis identifies consent-dependent/uncertain processing, but does not by itself prove that the underlying consent collection, recordkeeping and legal basis are compliant.",
        evidence=[{
            "processing_activities": len(activities),
            "consent_dependent": consent,
            "uncertain": uncertain,
        }],
        confidence=0.88,
        rule_name="CONSENT_DEPENDENT_PROCESSING",
        evaluation_reason=PARTIAL_AUTOMATED_EVIDENCE,
        evidence_scope="PROCESSING",
    )


def rule_consent_proof(adapter: EvidenceAdapter) -> Dict[str, Any]:
    """
    The website crawl can show a consent control/prompt, but proof of consent
    records generally requires backend/internal evidence.
    """
    result = adapter.step_result("STEP-05") or {}
    text = _norm(json.dumps(result, ensure_ascii=False))

    has_prompt = "consent_prompt" in text or "consent mechanism" in text

    if has_prompt:
        return make_result(
            PARTIAL_COMPLIANCE,
            "Consent-dependent processing or consent prompts were observed, but actual consent records proving notice and consent are not part of the automated crawl evidence.",
            evidence=[{"consent_prompt_observed": True}],
            confidence=0.84,
            rule_name="CONSENT_PROOF",
            evaluation_reason=PARTIAL_AUTOMATED_EVIDENCE,
            evidence_scope="PROCESSING",
        )

    return make_result(
        NOT_EVALUATED,
        "Proof of notice and consent requires consent-record evidence that is not available in the automated website audit.",
        rule_name="CONSENT_PROOF",
        evaluation_reason=INTERNAL_EVIDENCE_REQUIRED,
        evidence_scope="INTERNAL",
    )


# ---------------------------------------------------------------------------
# EXPLICIT CHECKLIST RULE MAP
# ---------------------------------------------------------------------------

# These are semantic mappings, not website-specific mappings.
# They cover common DPDP checklist controls represented in the supplied
# checklist and use the standardized evidence structure.

EXPLICIT_RULES = {
    "B5": lambda a: _rule_b5(a),
    "B6": lambda a: rule_notice_content(
        a, WITHDRAWAL_PATTERNS, "B6_NOTICE_WITHDRAWAL", "withdrawal"
    ),
    "B7": rule_purpose_disclosure,
    "B8": rule_authorized_contact,
    "B14": rule_withdrawal,
    "B15": lambda a: rule_notice_content(
        a, RIGHTS_PATTERNS, "B15_DATA_PRINCIPAL_RIGHTS", "Data Principal rights"
    ),
    "B16": lambda a: rule_notice_content(
        a, COMPLAINT_PATTERNS, "B16_COMPLAINT_INFORMATION", "complaint/grievance"
    ),
    "B18": rule_privacy_policy,
    "B22": rule_notice_timing,
    "B30": lambda a: _rule_cookie_inventory(a),
    "B32": rule_cookie_storage,
    "F18": rule_tls,
}

# Evaluation mode describes what kind of evidence is normally needed.
# It is intentionally separate from compliance_status.
RULE_EVALUATION_MODES = {
    "B5": EVAL_HYBRID,
    "B6": EVAL_AUTOMATED,
    "B7": EVAL_AUTOMATED,
    "B8": EVAL_AUTOMATED,
    "B14": EVAL_HYBRID,
    "B15": EVAL_AUTOMATED,
    "B16": EVAL_AUTOMATED,
    "B18": EVAL_AUTOMATED,
    "B22": EVAL_AUTOMATED,
    "B30": EVAL_AUTOMATED,
    "B32": EVAL_AUTOMATED,
    "F18": EVAL_AUTOMATED,
}



def _rule_b5(adapter: EvidenceAdapter) -> Dict[str, Any]:
    existence = rule_notice_existence(adapter)
    if existence["value"] == FAIL:
        return existence

    # Version control is not normally represented in the web crawl.
    internal = adapter.internal_for("B5")
    if internal is not None:
        return _manual_override_result("B5", internal, "B5_NOTICE_VERSION_CONTROL")

    return make_result(
        PARTIAL_COMPLIANCE,
        "A notice was detected, but notice version-control evidence is not represented in the automated consolidated audit JSON.",
        evidence=existence["evidence"],
        confidence=0.90,
        rule_name="B5_NOTICE_VERSION_CONTROL",
        evaluation_reason=PARTIAL_AUTOMATED_EVIDENCE,
        evidence_scope="NOTICE",
    )


def _rule_cookie_inventory(adapter: EvidenceAdapter) -> Dict[str, Any]:
    findings = adapter.scanner_findings("cookie_security_check")
    if findings is None and not adapter.storage_records():
        return make_result(
            NOT_EVALUATED,
            "Cookie/browser-storage inventory evidence is unavailable.",
            rule_name="COOKIE_TRACKER_INVENTORY",
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evidence_scope="STORAGE",
        )

    cookie_count = None
    if isinstance(findings, dict):
        auditor = findings.get("auditor_evidence", {})
        evidence = auditor.get("evidence", {}) if isinstance(auditor, dict) else {}
        cookie_count = evidence.get("cookie_count")

    return make_result(
        PARTIAL_COMPLIANCE,
        "Cookie/storage evidence is available, but a complete tracker/SDK inventory and legal classification cannot be established from the available automated evidence alone.",
        evidence=[{
            "cookie_count": cookie_count,
            "storage_records": len(adapter.storage_records()),
        }],
        confidence=0.82,
        rule_name="COOKIE_TRACKER_INVENTORY",
        evaluation_reason=PARTIAL_AUTOMATED_EVIDENCE,
        evidence_scope="STORAGE",
    )


# ---------------------------------------------------------------------------
# INTERNAL EVIDENCE SUPPORT
# ---------------------------------------------------------------------------

def _manual_override_result(
    checklist_code: str,
    internal: Any,
    rule_name: str,
) -> Dict[str, Any]:
    """
    Supports manual-audit integration.

    Accepted internal formats:
      {"status": "PASS", "reason": "...", "evidence": [...]}
      {"compliance_status": "FAIL", ...}
      "PASS"
    """
    if isinstance(internal, str):
        status = internal.upper().strip()
        return make_result(
            status if status in {
                PASS, FAIL, PARTIAL_COMPLIANCE, NOT_EVALUATED, NOT_APPLICABLE
            } else NOT_EVALUATED,
            "Manual/internal audit evidence supplied for this checklist item.",
            evidence=[{"internal_evidence": internal}],
            rule_name=rule_name,
            evaluation_type="MANUAL",
            evaluation_reason=EVIDENCE_OBSERVED,
            evaluation_mode=EVAL_HYBRID if checklist_code in RULE_EVALUATION_MODES and RULE_EVALUATION_MODES[checklist_code] == EVAL_HYBRID else EVAL_INTERNAL,
            evidence_scope="INTERNAL",
        )

    if isinstance(internal, dict):
        status = _first_non_empty(
            internal.get("status"),
            internal.get("compliance_status"),
            internal.get("value"),
        )
        status = _text(status).upper().strip()

        if status not in {
            PASS, FAIL, PARTIAL_COMPLIANCE, NOT_EVALUATED, NOT_APPLICABLE
        }:
            status = NOT_EVALUATED

        return make_result(
            status,
            _text(internal.get(
                "reason",
                "Manual/internal audit evidence supplied for this checklist item."
            )),
            evidence=internal.get("evidence", [internal]),
            confidence=internal.get("confidence"),
            rule_name=internal.get("rule_name", rule_name),
            evaluation_type="MANUAL",
            evaluation_reason=internal.get(
                "evaluation_reason",
                EVIDENCE_OBSERVED,
            ),
            evaluation_mode=internal.get(
                "evaluation_mode",
                EVAL_HYBRID if checklist_code in RULE_EVALUATION_MODES and RULE_EVALUATION_MODES[checklist_code] == EVAL_HYBRID else EVAL_INTERNAL,
            ),
            evidence_scope="INTERNAL",
        )

    return make_result(
        NOT_EVALUATED,
        f"Internal evidence for {checklist_code} is not in a recognized format.",
        rule_name=rule_name,
        evaluation_type="MANUAL",
        evaluation_reason=EVIDENCE_UNAVAILABLE,
        evidence_scope="INTERNAL",
    )


# ---------------------------------------------------------------------------
# GENERIC CHECKLIST CLASSIFICATION
# ---------------------------------------------------------------------------

def classify_evidence_scope(
    checklist_code: str,
    question: str,
    evidence_to_check: str,
) -> str:
    """
    Classify the primary evidence scope required by the checklist item.

    This is deliberately conservative and is used only to determine what
    evidence source can reasonably evaluate the question. It does not itself
    produce compliance.
    """
    text = _norm(" ".join([
        checklist_code or "",
        question or "",
        evidence_to_check or "",
    ]))

    if any(k in text for k in (
        "approved data protection policy",
        "board approval",
        "management reporting",
        "contract",
        "vendor",
        "dpa",
        "data processing agreement",
        "internal audit",
        "audit charter",
        "penetration test report",
        "risk assessment",
        "retention schedule",
        "consent logs",
        "consent records",
        "records maintained",
        "access in machine-readable",
        "training",
        "governance",
        "organizational",
        "organisation",
        "procedure",
        "documented purpose register",
        "data flow diagram",
        "system configuration",
        "encryption at rest",
        "backup",
    )):
        return "INTERNAL"

    if any(k in text for k in (
        "notice", "privacy policy", "contact us", "website footer",
        "rights", "complaint", "grievance", "purpose of data",
        "language", "withdrawal",
    )):
        return "NOTICE"

    if any(k in text for k in (
        "cookie", "tracker", "sdk", "browser storage", "local storage",
        "session storage", "security header", "https", "tls",
        "transport", "csp", "hsts",
    )):
        return "TECHNICAL"

    if any(k in text for k in (
        "form", "field", "personal data collected", "data minimization",
        "mandatory", "optional", "collection point",
    )):
        return "COLLECTION"

    if any(k in text for k in (
        "consent", "pre-selected", "affirmative action", "preselected",
        "pre selected", "consent prompt", "processing activity",
    )):
        return "CONSENT"

    return "INTERNAL"


def _generic_rule_for_item(
    adapter: EvidenceAdapter,
    checklist_code: str,
    question: str,
    evidence_to_check: str,
) -> Dict[str, Any]:
    """
    Generic fallback.

    Important:
      It does NOT guess PASS/FAIL from keywords.
      It returns INTERNAL_EVIDENCE_REQUIRED when the question cannot be
      defensibly evaluated from automated JSON evidence.
    """
    scope = classify_evidence_scope(
        checklist_code,
        question,
        evidence_to_check,
    )

    internal = adapter.internal_for(checklist_code)
    if internal is not None:
        return _manual_override_result(
            checklist_code,
            internal,
            f"{checklist_code}_INTERNAL_EVIDENCE",
        )

    capabilities = evidence_capabilities(adapter)

    if scope == "INTERNAL":
        return make_result(
            NOT_EVALUATED,
            "This checklist item requires organizational/internal evidence that is not represented in the automated website audit JSON.",
            evidence=[{
                "evidence_scope": "internal",
                "required_for_code": checklist_code,
            }],
            rule_name=f"{checklist_code}_INTERNAL_EVIDENCE_REQUIRED",
            evaluation_type="INTERNAL",
            evaluation_reason=INTERNAL_EVIDENCE_REQUIRED,
            evaluation_mode=EVAL_INTERNAL,
            evidence_scope="INTERNAL",
        )

    # If an item is clearly website/technical/collection-oriented but there is
    # no corresponding evidence capability, explain why it is unevaluated.
    scope_to_capability = {
        "NOTICE": "notice",
        "TECHNICAL": "https",
        "COLLECTION": "collection",
        "CONSENT": "processing",
    }

    capability = scope_to_capability.get(scope)
    if capability and not capabilities.get(capability, False):
        return make_result(
            NOT_EVALUATED,
            f"The checklist item appears automatable from {scope.lower()} evidence, but the corresponding evidence is not present in the consolidated audit JSON.",
            evidence=[{
                "evidence_scope": scope,
                "capability_available": False,
                "required_for_code": checklist_code,
            }],
            rule_name=f"{checklist_code}_EVIDENCE_UNAVAILABLE",
            evaluation_reason=EVIDENCE_UNAVAILABLE,
            evaluation_mode=EVAL_AUTOMATED,
            evidence_scope=scope,
        )

    return make_result(
        NOT_EVALUATED,
        "Relevant evidence is available or the item is potentially automatable, but no deterministic rule has been defined for this specific checklist requirement. Manual/internal evidence can be supplied through the audit workflow.",
        evidence=[{
            "evidence_scope": scope,
            "capabilities": capabilities,
        }],
        rule_name=f"{checklist_code}_RULE_REQUIRED",
        evaluation_reason=RULE_NOT_DEFINED,
        evaluation_mode=EVAL_HYBRID if scope != "INTERNAL" else EVAL_INTERNAL,
        evidence_scope=scope,
    )


# ---------------------------------------------------------------------------
# CHECKLIST EVALUATION
# ---------------------------------------------------------------------------

def evaluate_excel_checklist(
    checklist_no: Any,
    checklist_code: str,
    question: str,
    evidence_to_check: str,
    consolidated_data: Dict[str, Any],
    internal_evidence: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    code = _text(checklist_code).strip().upper()
    adapter = EvidenceAdapter(consolidated_data, internal_evidence)

    # Manual evidence is deliberately allowed to complete or override an
    # internal-only control, but automated evidence is not silently replaced.
    internal = adapter.internal_for(code)

    rule = EXPLICIT_RULES.get(code)
    if rule:
        automated_result = rule(adapter)

        # Internal evidence can strengthen an automated partial result, but
        # automated evidence should not be silently discarded.
        if internal is not None:
            manual = _manual_override_result(
                code,
                internal,
                automated_result.get("rule_name") or f"{code}_RULE",
            )
            manual["automated_evidence"] = automated_result
            manual["reason"] = (
                f"Manual/internal evidence was supplied for {code}; "
                "automated evidence is retained separately."
            )
            manual["evaluation_mode"] = RULE_EVALUATION_MODES.get(
                code, manual.get("evaluation_mode", EVAL_INTERNAL)
            )
            return manual

        automated_result["evaluation_mode"] = RULE_EVALUATION_MODES.get(
            code, automated_result.get("evaluation_mode", EVAL_AUTOMATED)
        )
        return automated_result

    return _generic_rule_for_item(
        adapter,
        code,
        question or "",
        evidence_to_check or "",
    )


def evaluate_all_excel_checklists(
    checklist_rows: Sequence[Dict[str, Any]],
    consolidated_data: Dict[str, Any],
    internal_evidence: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    results = []

    for row in checklist_rows:
        result = evaluate_excel_checklist(
            checklist_no=row.get("checklist_no"),
            checklist_code=row.get("checklist_code"),
            question=row.get("question"),
            evidence_to_check=row.get("evidence_to_check"),
            consolidated_data=consolidated_data,
            internal_evidence=internal_evidence,
        )

        results.append({
            "checklist_no": row.get("checklist_no"),
            "checklist_code": row.get("checklist_code"),
            "compliance_area": row.get("compliance_area"),
            "dpdp_clause": row.get("dpdp_clause"),
            "question": row.get("question"),
            "level": row.get("level"),
            "evidence_to_check": row.get("evidence_to_check"),
            "compliance_status": result["value"],
            "reason": result["reason"],
            "evidence": result.get("evidence", []),
            "confidence": result.get("confidence"),
            "rule_name": result.get("rule_name"),
            "evaluation_type": result.get("evaluation_type"),
            "evaluation_reason": result.get("evaluation_reason"),
            "evaluation_mode": result.get("evaluation_mode"),
            "evidence_scope": result.get("evidence_scope"),
            "evidence_basis": result.get("evidence_basis"),
            "discrepancies": result.get("discrepancies", []),
        })

    return results


# ---------------------------------------------------------------------------
# SUMMARY
# ---------------------------------------------------------------------------

def summarize_results(results: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    counts = Counter(
        result.get("compliance_status", NOT_EVALUATED)
        for result in results
    )

    return {
        "total_checklists": len(results),
        "compliance": counts.get(PASS, 0),
        "non_compliance": counts.get(FAIL, 0),
        "partial_compliance": counts.get(PARTIAL_COMPLIANCE, 0),
        "not_evaluated": counts.get(NOT_EVALUATED, 0),
        "not_applicable": counts.get(NOT_APPLICABLE, 0),
    }


# ---------------------------------------------------------------------------
# DISCREPANCY DETECTION
# ---------------------------------------------------------------------------

def _detect_step02_discrepancy(adapter: EvidenceAdapter) -> List[Dict[str, Any]]:
    """
    Detect conflict between detailed STEP-02 timing and summary status.

    Detailed observations have precedence. The discrepancy is retained so
    reports can explain why the engine did not blindly use the aggregate.
    """
    result = adapter.step_result("STEP-02")
    if not result:
        return []

    summary = adapter.notice_summary()
    detailed = _timing_status(adapter)

    if detailed.get("source") != "detailed_STEP-02":
        return []

    summary_failed = _safe_int(
        summary.get("collection_points_with_failed_timing")
    )
    summary_total = _safe_int(
        summary.get("total_collection_points")
    )

    if summary_total <= 0:
        return []

    detailed_status = detailed.get("status")

    if (
        summary_failed == summary_total
        and detailed_status == PASS
    ):
        return [{
            "source": "STEP-02",
            "type": "SUMMARY_VS_DETAIL_CONFLICT",
            "summary": {
                "total_collection_points": summary_total,
                "failed_timing": summary_failed,
            },
            "detailed": {
                "status": detailed_status,
                "before": detailed.get("before"),
                "at": detailed.get("at"),
                "after": detailed.get("after"),
            },
            "resolution": "Detailed collection-point timing evidence takes precedence over aggregate summary counters.",
        }]

    return []


# ---------------------------------------------------------------------------
# COMPLETE AUDIT API
# ---------------------------------------------------------------------------

def evaluate_audit(
    consolidated_data: Dict[str, Any],
    checklist_rows: Sequence[Dict[str, Any]],
    internal_evidence: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Main backend-facing API.

    Returns the same checklist-oriented structure expected by the report/API,
    with additional evidence metadata.
    """
    adapter = EvidenceAdapter(consolidated_data, internal_evidence)

    results = evaluate_all_excel_checklists(
        checklist_rows=checklist_rows,
        consolidated_data=consolidated_data,
        internal_evidence=internal_evidence,
    )

    discrepancies = _detect_step02_discrepancy(adapter)

    if discrepancies:
        for result in results:
            if result.get("checklist_code") == "B22":
                result["discrepancies"] = deepcopy(discrepancies)

    # Attach source metadata without depending on a target website.
    audit_meta = consolidated_data.get("audit", {})
    checklist_meta = consolidated_data.get("checklist", {})

    return {
        "success": True,
        "audit": audit_meta if isinstance(audit_meta, dict) else {},
        "checklist": checklist_meta if isinstance(checklist_meta, dict) else {},
        "summary": summarize_results(results),
        "evidence_capabilities": evidence_capabilities(adapter),
        "evidence_discrepancies": discrepancies,
        "results": results,
    }


# ---------------------------------------------------------------------------
# OPTIONAL EXCEL LOADER
# ---------------------------------------------------------------------------

def load_checklist_from_excel(
    excel_path: str,
    sheet_name: str = "DPDP Audit Checklist",
) -> List[Dict[str, Any]]:
    """
    Optional convenience loader.

    The backend can instead pass already-parsed checklist rows to keep the rule
    engine independent of Excel handling.
    """
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ImportError(
            "openpyxl is required only when loading the checklist directly from Excel."
        ) from exc

    workbook = load_workbook(excel_path, data_only=True, read_only=True)
    if sheet_name not in workbook.sheetnames:
        raise ValueError(
            f"Checklist sheet '{sheet_name}' was not found. "
            f"Available sheets: {workbook.sheetnames}"
        )

    ws = workbook[sheet_name]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []

    # Locate headers robustly.
    header_index = None
    headers = []
    aliases = {
        "checklist_no": {
            "checklist no", "checklist_no", "s.no", "sl no", "sl. no",
            "serial no", "serial number"
        },
        "checklist_code": {
            "checklist code", "code", "checklist_code"
        },
        "compliance_area": {
            "compliance area", "area", "compliance_area"
        },
        "dpdp_clause": {
            "dpdp clause", "clause", "dpdp_clause", "section"
        },
        "question": {
            "question", "checklist question", "requirement"
        },
        "level": {
            "level", "priority level"
        },
        "evidence_to_check": {
            "evidence to check", "evidence", "evidence_to_check"
        },
    }

    for index, row in enumerate(rows[:15]):
        normalized = [_norm(cell) for cell in row]
        score = 0
        for cell in normalized:
            if any(cell in alias_set for alias_set in aliases.values()):
                score += 1
        if score >= 2:
            header_index = index
            headers = normalized
            break

    if header_index is None:
        raise ValueError("Could not identify the checklist header row.")

    def find_column(field: str) -> Optional[int]:
        for idx, header in enumerate(headers):
            if header in aliases[field]:
                return idx
        return None

    columns = {field: find_column(field) for field in aliases}

    checklist_rows = []
    for row in rows[header_index + 1:]:
        if not any(cell not in (None, "") for cell in row):
            continue

        def cell(field: str) -> Any:
            idx = columns.get(field)
            if idx is None or idx >= len(row):
                return None
            return row[idx]

        code = cell("checklist_code")
        question = cell("question")

        if not code and not question:
            continue

        checklist_rows.append({
            "checklist_no": cell("checklist_no"),
            "checklist_code": _text(code).strip(),
            "compliance_area": cell("compliance_area"),
            "dpdp_clause": cell("dpdp_clause"),
            "question": cell("question"),
            "level": cell("level"),
            "evidence_to_check": cell("evidence_to_check"),
        })

    return checklist_rows


# ---------------------------------------------------------------------------
# FILE/JSON CONVENIENCE API
# ---------------------------------------------------------------------------

def evaluate_audit_files(
    audit_json_path: str,
    checklist_excel_path: str,
    sheet_name: str = "DPDP Audit Checklist",
    internal_evidence: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    with open(audit_json_path, "r", encoding="utf-8") as handle:
        audit_data = json.load(handle)

    checklist_rows = load_checklist_from_excel(
        checklist_excel_path,
        sheet_name=sheet_name,
    )

    return evaluate_audit(
        consolidated_data=audit_data,
        checklist_rows=checklist_rows,
        internal_evidence=internal_evidence,
    )


# ---------------------------------------------------------------------------
# BACKWARD-COMPATIBLE ALIASES
# ---------------------------------------------------------------------------

def get_steps(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    return EvidenceAdapter(data).steps()


def get_step(data: Dict[str, Any], step_id: str) -> Optional[Dict[str, Any]]:
    return EvidenceAdapter(data).step(step_id)


def get_step_result(
    data: Dict[str, Any],
    step_id: str,
) -> Optional[Dict[str, Any]]:
    return EvidenceAdapter(data).step_result(step_id)


def get_scanner(
    data: Dict[str, Any],
    scanner_key: str,
) -> Optional[Dict[str, Any]]:
    return EvidenceAdapter(data).scanner(scanner_key)


def get_scanner_findings(
    data: Dict[str, Any],
    scanner_key: str,
) -> Optional[Dict[str, Any]]:
    return EvidenceAdapter(data).scanner_findings(scanner_key)


__all__ = [
    "PASS",
    "FAIL",
    "PARTIAL_COMPLIANCE",
    "NOT_EVALUATED",
    "NOT_APPLICABLE",
    "EvidenceAdapter",
    "evaluate_excel_checklist",
    "evaluate_all_excel_checklists",
    "evaluate_audit",
    "evaluate_audit_files",
    "load_checklist_from_excel",
    "summarize_results",
]
