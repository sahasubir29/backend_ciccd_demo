import json
import requests


OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
OLLAMA_MODEL = "qwen3:8b"


ALLOWED_VALUES = {
    "PASS",
    "FAIL",
    "PARTIAL_COMPLIANCE",
    "NOT_EVALUATED",
    "NOT_APPLICABLE",
}


VALUE_TO_STATUS = {
    "PASS": "COMPLIANCE",
    "FAIL": "NON_COMPLIANCE",
    "PARTIAL_COMPLIANCE": "PARTIAL_COMPLIANCE",
    "NOT_EVALUATED": "NOT_EVALUATED",
    "NOT_APPLICABLE": "NOT_APPLICABLE",
}


SYSTEM_PROMPT = """
You are a Data Protection compliance auditor.

You will receive:

1. A compliance checklist.
2. Complete consolidated audit evidence from:
   - Security Scanner
   - Consent Management

Evaluate EVERY checklist item strictly against the supplied evidence.

Allowed values are ONLY:

PASS
FAIL
PARTIAL_COMPLIANCE
NOT_EVALUATED
NOT_APPLICABLE

Definitions:

PASS:
The supplied evidence clearly demonstrates compliance.

FAIL:
The supplied evidence clearly demonstrates non-compliance.

PARTIAL_COMPLIANCE:
The evidence demonstrates that some requirements of the checklist are
satisfied while other requirements are not satisfied.

NOT_EVALUATED:
There is insufficient evidence to make a reliable compliance decision.

NOT_APPLICABLE:
The checklist requirement genuinely does not apply to the audited
application.

IMPORTANT RULES:

- Never invent evidence.
- Never invent evidence references.
- Never infer compliance when evidence is missing.
- Missing or insufficient evidence MUST result in NOT_EVALUATED.
- Do not use REVIEW.
- Do not use any value other than the five allowed values.
- Evaluate every checklist item.
- Use the actual supplied evidence.
- Evidence must identify where the conclusion came from.
- Keep the explanation concise and auditor-friendly.

Return ONLY valid JSON.

Required JSON structure:

{
    "results": [
        {
            "checklist_id": 123,
            "domain": "Notice and Transparency",
            "checklist": "Personal data notice is provided before or at the time of collection.",
            "evidence": [
                {
                    "source": "Consent Management",
                    "step": "STEP-02",
                    "description": "Notice was detected after the personal-data collection point.",
                    "reference": "..."
                }
            ],
            "value": "FAIL",
            "confidence": 0.95,
            "reason": "The evidence shows that the notice was displayed after collection."
        }
    ]
}
"""


def _clean_json_response(raw_text):
    """
    Remove accidental markdown code fences if the model returns them.
    """

    raw_text = raw_text.strip()

    if raw_text.startswith("```"):
        lines = raw_text.splitlines()

        if lines and lines[0].startswith("```"):
            lines = lines[1:]

        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]

        raw_text = "\n".join(lines).strip()

    return raw_text


def _validate_result(result):
    """
    Validate and normalize LLM output.
    """

    if not isinstance(result, dict):
        raise ValueError("LLM response must be a JSON object.")

    results = result.get("results")

    if not isinstance(results, list):
        raise ValueError("LLM response must contain a 'results' list.")

    validated = []

    for item in results:

        if not isinstance(item, dict):
            raise ValueError("Each checklist result must be an object.")

        checklist_id = item.get("checklist_id")
        value = str(item.get("value", "")).upper().strip()

        if not checklist_id:
            raise ValueError("checklist_id is missing.")

        if value not in ALLOWED_VALUES:
            raise ValueError(
                f"Invalid AI value '{value}'. "
                f"Allowed values: {sorted(ALLOWED_VALUES)}"
            )

        evidence = item.get("evidence", [])

        if not isinstance(evidence, list):
            evidence = []

        confidence = item.get("confidence")

        if confidence is not None:
            try:
                confidence = float(confidence)
            except (TypeError, ValueError):
                confidence = None

        if confidence is not None:
            confidence = max(0.0, min(1.0, confidence))

        validated.append(
            {
                "checklist_id": checklist_id,
                "domain": item.get("domain"),
                "checklist": item.get("checklist"),
                "evidence": evidence,
                "value": value,
                "status": VALUE_TO_STATUS[value],
                "confidence": confidence,
                "reason": item.get("reason", ""),
            }
        )

    return validated


def evaluate_checklists(checklist_data, consolidated_data):
    """
    Send checklist + consolidated audit evidence to local Ollama/Qwen.
    """

    prompt = f"""
CHECKLIST:

{json.dumps(checklist_data, indent=2, ensure_ascii=False)}

COMPLETE CONSOLIDATED AUDIT EVIDENCE:

{json.dumps(consolidated_data, indent=2, ensure_ascii=False)}

Evaluate every checklist item according to the system instructions.
"""

    response = requests.post(
        OLLAMA_URL,
        json={
            "model": OLLAMA_MODEL,
            "prompt": SYSTEM_PROMPT + "\n\n" + prompt,
            "stream": False,
            "format": "json",
            "options": {
                "temperature": 0,
            },
        },
        timeout=300,
    )

    response.raise_for_status()

    data = response.json()

    raw_response = data.get("response", "")
    print("\n========== OLLAMA RAW RESPONSE ==========")
    print(raw_response)
    print("=========================================\n")

    if not raw_response:
        raise ValueError("Ollama returned an empty response.")

    raw_response = _clean_json_response(raw_response)

    try:
        parsed = json.loads(raw_response)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON returned by Ollama: {exc}"
        )

    return _validate_result(parsed)