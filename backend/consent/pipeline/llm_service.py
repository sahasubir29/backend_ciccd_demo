import json
import re
import requests


OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "llama3:latest"


def call_llm(prompt):
    response = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": 0,
            },
        },
        timeout=120,
    )

    response.raise_for_status()
    return response.json().get("response", "")


def extract_json(text):
    """
    Extract JSON array from LLM response.
    Handles markdown ```json blocks also.
    """

    try:
        cleaned = re.sub(
            r"```(?:json)?",
            "",
            text,
            flags=re.IGNORECASE,
        )

        cleaned = cleaned.replace("```", "")

        match = re.search(
            r"\[[\s\S]*\]",
            cleaned,
        )

        if not match:
            return {
                "error": "No JSON array found",
                "raw": text,
            }

        return json.loads(match.group())

    except Exception as exc:
        return {
            "error": str(exc),
            "raw": text,
        }


def analyze_form(fields, consent_text, policy):
    prompt = f"""
You are checking website form fields for Indian DPDP consent compliance.

Analyse each field using these rules:
1. The user should understand why the field is collected.
2. Consent should be clear, specific, informed, and unambiguous where consent is the basis.
3. Optional marketing or tracking consent should not be bundled with required account/contact form submission.
4. Purpose should be consistent with the privacy policy if a policy is available.
5. Unnecessary or excessive personal data collection should be marked non-compliant.
6. A field can be compliant without a separate checkbox if the form context clearly explains a necessary purpose, such as replying to a contact request.

Fields JSON:
{json.dumps(fields, ensure_ascii=False)}

Nearby Form / Consent Text:
{consent_text}

Privacy Policy Text:
{policy[:8000]}

Return JSON ARRAY only. No markdown. No explanation outside JSON.

Each array item must have exactly this structure:
[
  {{
    "field": "field name or label",
    "consent_present": true,
    "explicit_consent": false,
    "purpose": "purpose explained to the user",
    "purpose_valid": true,
    "compliant": true,
    "issues": [],
    "recommendation": "short fix if needed"
  }}
]
"""

    print("[CONSENT_PIPELINE] Before Ollama call", flush=True)

    raw = call_llm(prompt)

    print("[CONSENT_PIPELINE] After Ollama call", flush=True)
    parsed = extract_json(raw)

    return parsed if isinstance(parsed, list) else [parsed]