import requests
from bs4 import BeautifulSoup
import time


def extract_policy(policy_url):

    if not policy_url:
        return {
            "found": False,
            "url": None,
            "content": ""
        }

    try:
        start = time.time()

        response = requests.get(
            policy_url,
            timeout=(5, 15),  # ✅ total ~20 sec max
            headers={
                "User-Agent": (
                    "Mozilla/5.0 "
                    "(Windows NT 10.0; Win64; x64)"
                )
            },
            allow_redirects=True
        )

        # ✅ hard timeout guard (extra safety)
        if time.time() - start > 20:
            raise Exception("Policy fetch exceeded 20s")

        if response.status_code != 200:
            raise Exception(f"Bad status: {response.status_code}")

        soup = BeautifulSoup(
            response.text,
            "html.parser"
        )

        for tag in soup(
            ["script", "style", "noscript", "svg"]
        ):
            tag.decompose()

        text = soup.get_text(
            separator=" ",
            strip=True
        )

        return {
            "found": True,
            "url": policy_url,
            "content": text[:50000]
        }

    except Exception as exc:

        print(f"[POLICY SKIPPED] {policy_url} → {exc}")

        # ✅ IMPORTANT: do NOT break scan
        return {
            "found": False,
            "url": policy_url,
            "content": "",
            "error": str(exc)
        }