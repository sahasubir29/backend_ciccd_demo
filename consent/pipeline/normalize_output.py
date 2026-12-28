from collections import defaultdict


def is_valid_field(analysis):
    if not isinstance(analysis, dict):
        return False

    if analysis.get("error"):
        return False

    if not analysis.get("field"):
        return False

    return True


def normalize_bool(value, default=False):
    if isinstance(value, bool):
        return value

    if isinstance(value, str):
        cleaned = value.strip().lower()

        if cleaned in ["true", "yes", "1", "y"]:
            return True

        if cleaned in ["false", "no", "0", "n"]:
            return False

    if value is None:
        return default

    return bool(value)


def get_field_status(
    consent_present,
    explicit_consent,
    purpose_valid,
    compliant,
):
    consent_present = normalize_bool(
        consent_present,
        default=False,
    )

    explicit_consent = normalize_bool(
        explicit_consent,
        default=False,
    )

    purpose_valid = normalize_bool(
        purpose_valid,
        default=True,
    )

    if compliant is not None:
        compliant = normalize_bool(
            compliant,
            default=True,
        )

        if compliant is False:
            return "NON_COMPLIANT"

    if purpose_valid is False:
        return "NON_COMPLIANT"

    if consent_present and explicit_consent and purpose_valid:
        return "COMPLIANT"

    if consent_present and not explicit_consent and purpose_valid:
        return "PARTIAL"

    return "NON_COMPLIANT"


def normalize_field(entry):
    analysis = entry.get("analysis", {})

    if not is_valid_field(analysis):
        return None

    consent_present = normalize_bool(
        analysis.get("consent_present", False),
        default=False,
    )

    explicit_consent = normalize_bool(
        analysis.get("explicit_consent", False),
        default=False,
    )

    purpose_valid = normalize_bool(
        analysis.get("purpose_valid", True),
        default=True,
    )

    compliant = analysis.get("compliant")

    status = get_field_status(
        consent_present=consent_present,
        explicit_consent=explicit_consent,
        purpose_valid=purpose_valid,
        compliant=compliant,
    )

    return {
        "field_name": analysis.get("field"),
        "status": status,
        "purpose": analysis.get("purpose", ""),
        "purpose_valid": purpose_valid,
        "issues": analysis.get("issues", []),
        "recommendation": analysis.get("recommendation", ""),
        "consent": {
            "present": consent_present,
            "explicit": explicit_consent,
        },
        "raw_analysis": analysis,
    }


def normalize_output(raw_results):
    grouped = defaultdict(list)
    errors = []

    total_raw_fields = 0
    total_valid_fields = 0

    for item in raw_results:
        total_raw_fields += 1

        url = item.get("page_url")
        analysis = item.get("analysis", {})

        if not is_valid_field(analysis):
            errors.append(
                {
                    "page_url": url,
                    "field": item.get("field"),
                    "analysis": analysis,
                }
            )
            continue

        field = normalize_field(item)

        if not field:
            errors.append(
                {
                    "page_url": url,
                    "field": item.get("field"),
                    "analysis": analysis,
                }
            )
            continue

        total_valid_fields += 1
        grouped[url].append(field)

    pages = []

    for url, fields in grouped.items():
        total = len(fields)

        compliant = sum(
            1 for field in fields
            if field["status"] == "COMPLIANT"
        )

        partial = sum(
            1 for field in fields
            if field["status"] == "PARTIAL"
        )

        non_compliant = sum(
            1 for field in fields
            if field["status"] == "NON_COMPLIANT"
        )

        if non_compliant > 0:
            page_status = "NON_COMPLIANT"
        elif partial > 0:
            page_status = "PARTIAL"
        else:
            page_status = "COMPLIANT"

        pages.append(
            {
                "url": url,
                "status": page_status,
                "summary": {
                    "total_fields": total,
                    "compliant": compliant,
                    "partial": partial,
                    "non_compliant": non_compliant,
                },
                "fields": fields,
            }
        )

    total_pages = len(pages)

    compliant_pages = sum(
        1 for page in pages
        if page["status"] == "COMPLIANT"
    )

    partial_pages = sum(
        1 for page in pages
        if page["status"] == "PARTIAL"
    )

    non_compliant_pages = sum(
        1 for page in pages
        if page["status"] == "NON_COMPLIANT"
    )

    return {
        "scan_summary": {
            "total_pages": total_pages,
            "compliant_pages": compliant_pages,
            "partial_pages": partial_pages,
            "non_compliant_pages": non_compliant_pages,
            "total_raw_fields": total_raw_fields,
            "total_valid_fields": total_valid_fields,
            "dropped_fields": total_raw_fields - total_valid_fields,
        },
        "pages": pages,
        "errors": errors,
    }