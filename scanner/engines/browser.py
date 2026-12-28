from playwright.sync_api import sync_playwright
from urllib.parse import urljoin
import re


def scan_page(url):

    findings = []

    with sync_playwright() as p:

        browser = p.chromium.launch(headless=True)

        page = browser.new_page()

        page.goto(
            url,
            wait_until="networkidle",
            timeout=60000
        )

        title = page.title()

        # -----------------------------
        # INPUT FIELD DETECTION
        # -----------------------------

        inputs = page.locator("input")

        input_count = inputs.count()

        sensitive_keywords = {
            "EMAIL_FIELD": [
                "email"
            ],

            "PHONE_FIELD": [
                "phone",
                "mobile",
                "contact",
                "tel"
            ],

            "PASSWORD_FIELD": [
                "password",
                "passcode",
                "otp"
            ],

            "AADHAAR_FIELD": [
                "aadhaar",
                "aadhar"
            ],

            "PAN_FIELD": [
                "pan"
            ],

            "NAME_FIELD": [
                "name",
                "fullname",
                "first_name",
                "last_name"
            ]
        }

        severity_mapping = {
            "EMAIL_FIELD": "MEDIUM",
            "PHONE_FIELD": "MEDIUM",
            "PASSWORD_FIELD": "HIGH",
            "AADHAAR_FIELD": "CRITICAL",
            "PAN_FIELD": "CRITICAL",
            "NAME_FIELD": "LOW"
        }

        detected_types = set()

        for i in range(input_count):

            input_element = inputs.nth(i)

            input_name = (
                input_element.get_attribute("name") or ""
            ).lower()

            input_id = (
                input_element.get_attribute("id") or ""
            ).lower()

            input_placeholder = (
                input_element.get_attribute("placeholder") or ""
            ).lower()

            input_type = (
                input_element.get_attribute("type") or ""
            ).lower()

            combined_text = " ".join([
                input_name,
                input_id,
                input_placeholder,
                input_type
            ])

            # detect by keywords
            for finding_type, keywords in sensitive_keywords.items():

                for keyword in keywords:

                    if keyword in combined_text:

                        if (
                            finding_type,
                            keyword
                        ) not in detected_types:

                            findings.append({
                                "finding_type": finding_type,
                                "severity": severity_mapping[finding_type],
                                "title": f"{finding_type} Detected",
                                "description": (
                                    f"Sensitive field detected using keyword: {keyword}"
                                ),
                                "metadata": {
                                    "url": url,
                                    "keyword": keyword,
                                    "input_name": input_name,
                                    "input_id": input_id,
                                    "input_type": input_type
                                }
                            })

                            detected_types.add(
                                (finding_type, keyword)
                            )

        # -----------------------------
        # FILE UPLOAD DETECTION
        # -----------------------------

        file_inputs = page.locator('input[type="file"]').count()

        if file_inputs > 0:

            findings.append({
                "finding_type": "FILE_UPLOAD",
                "severity": "HIGH",
                "title": "File Upload Detected",
                "description": (
                    f"{file_inputs} file upload fields detected"
                ),
                "metadata": {
                    "url": url,
                    "count": file_inputs
                }
            })

        # -----------------------------
        # COOKIE DETECTION
        # -----------------------------

        cookies = page.context.cookies()

        if len(cookies) > 0:

            findings.append({
                "finding_type": "COOKIE",
                "severity": "LOW",
                "title": "Cookies Detected",
                "description": (
                    f"{len(cookies)} cookies detected"
                ),
                "metadata": {
                    "url": url,
                    "count": len(cookies)
                }
            })

        # -----------------------------
        # TRACKER DETECTION
        # -----------------------------

        page_content = page.content().lower()

        trackers = {
            "Google Analytics": [
                "google-analytics",
                "gtag"
            ],

            "Meta Pixel": [
                "facebook pixel",
                "connect.facebook.net"
            ],

            "Hotjar": [
                "hotjar"
            ]
        }

        for tracker_name, patterns in trackers.items():

            for pattern in patterns:

                if pattern in page_content:

                    findings.append({
                        "finding_type": "TRACKER",
                        "severity": "LOW",
                        "title": f"{tracker_name} Detected",
                        "description": (
                            f"{tracker_name} tracker found"
                        ),
                        "metadata": {
                            "url": url,
                            "pattern": pattern
                        }
                    })

                    break

        # -----------------------------
        # INTERNAL LINKS
        # -----------------------------

        anchors = page.locator("a")

        links = []

        count = anchors.count()

        for i in range(count):

            href = anchors.nth(i).get_attribute("href")

            if href:

                absolute_url = urljoin(url, href)

                links.append(absolute_url)

        result = {
            "title": title,
            "url": url,
            "inputs_found": input_count,
            "cookies_found": len(cookies),
            "links_found": len(links)
        }

        browser.close()

        return {
            "result": result,
            "findings": findings,
            "links": links
        }