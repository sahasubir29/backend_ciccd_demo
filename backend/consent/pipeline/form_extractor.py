from bs4 import BeautifulSoup


def get_label(input_field, soup):
    field_id = input_field.get("id")

    if field_id:
        label = soup.find("label", {"for": field_id})
        if label:
            return label.get_text(strip=True)

    parent = input_field.find_parent("label")
    return parent.get_text(strip=True) if parent else ""


def get_context(input_field):
    parent = input_field.find_parent()
    return parent.get_text(" ", strip=True)[:300] if parent else ""


def get_options(input_field):
    if input_field.name == "select":
        return [
            opt.get_text(strip=True)
            for opt in input_field.find_all("option")
        ]

    return []


def build_field(field, soup):
    return {
        "name": field.get("name") or field.get("id"),
        "type": field.get("type", field.name),
        "required": field.has_attr("required"),
        "label": get_label(field, soup),
        "placeholder": field.get("placeholder"),
        "context": get_context(field),
        "options": get_options(field),
        "value": field.get("value"),
    }


def extract_forms(pages):
    forms_data = []

    for page in pages:
        soup = BeautifulSoup(page["html"], "html.parser")
        page_url = page["url"]

        forms = soup.find_all("form")

        for form in forms:
            form_text = form.get_text(" ", strip=True)[:1000]

            inputs = form.find_all([
                "input",
                "textarea",
                "select",
                "button",
            ])

            fields = [
                build_field(field, soup)
                for field in inputs
            ]

            forms_data.append({
                "page_url": page_url,
                "action": form.get("action"),
                "method": form.get("method"),
                "form_text": form_text,
                "fields": fields,
            })

        # Fallback for React pages where inputs exist without <form>
        if not forms:
            loose_inputs = soup.find_all([
                "input",
                "textarea",
                "select",
            ])

            if loose_inputs:
                fields = [
                    build_field(field, soup)
                    for field in loose_inputs
                ]

                forms_data.append({
                    "page_url": page_url,
                    "action": None,
                    "method": None,
                    "form_text": soup.get_text(" ", strip=True)[:1000],
                    "fields": fields,
                })

    return forms_data