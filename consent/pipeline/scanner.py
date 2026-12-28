from .crawler import crawl_website
from .form_extractor import extract_forms
from .policy_extractor import extract_policy
from .llm_service import analyze_form
from .normalize_output import normalize_output


IGNORED_FIELD_TYPES = [
    "submit",
    "button",
    "hidden",
    "reset",
    "image",
]


def scan_website(url):
    crawl_result = crawl_website(url)

    pages = crawl_result.get("pages", [])

    forms = extract_forms(pages) or []

    policy_url = crawl_result.get("policy_url")
    policy = extract_policy(policy_url) if policy_url else {
        "found": False,
        "content": ""
    }

    policy_text = policy.get("content", "")

    results = []

    print(f"[CONSENT_PIPELINE] Forms extracted: {len(forms)}", flush=True)

    llm_calls = 0

    for form in forms:
        fields = [
            f for f in form.get("fields", [])
            if f.get("type") not in IGNORED_FIELD_TYPES
        ]

        if not fields:
            print(
                f"[CONSENT_PIPELINE] Skipping form on {form.get('page_url')} because it has no useful fields",
                flush=True
            )
            continue

        try:
            llm_calls += 1

            print(
                f"[CONSENT_PIPELINE] LLM call #{llm_calls} | "
                f"page={form.get('page_url')} | "
                f"fields={len(fields)}",
                flush=True
            )

            analysis_list = analyze_form(
                fields,
                form.get("form_text", ""),
                policy_text
            )

            print(
                f"[CONSENT_PIPELINE] LLM call #{llm_calls} completed",
                flush=True
            )

            for analysis in analysis_list:
                if not isinstance(analysis, dict):
                    continue

                results.append({
                    "page_url": form.get("page_url"),
                    "field": analysis.get("field"),
                    "analysis": analysis
                })

        except Exception as e:
            print(
                f"[CONSENT_PIPELINE] LLM call failed on {form.get('page_url')}: {e}",
                flush=True
            )

            results.append({
                "page_url": form.get("page_url"),
                "field": None,
                "analysis": {
                    "error": str(e),
                    "field": None
                }
            })

    print(f"[CONSENT_PIPELINE] Total LLM calls: {llm_calls}", flush=True)

    return {
        "pages_crawled": crawl_result.get("pages_crawled", 0),
        "form_pages_found": crawl_result.get("form_pages_found", 0),
        "policy_url": policy_url,
        "policy_found": policy.get("found", False),
        "forms_found": len(forms),
        "results": normalize_output(results)
    }