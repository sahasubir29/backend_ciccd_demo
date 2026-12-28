from urllib.parse import urlparse

KEYWORDS = ["contact", "signup", "register", "login", "apply", "form"]
POLICY_KEYWORDS = ["privacy", "policy", "data-protection", "privacy-policy"]





def is_policy_link(link):
    if not link:
        return False

    return any(
        keyword in link.lower()
        for keyword in POLICY_KEYWORDS
    )


def is_valid_link(base_url, link):
    if not link:
        return False

    base_domain = urlparse(base_url).netloc
    link_domain = urlparse(link).netloc

    if base_domain != link_domain:
        return False

    # Always allow first-level links
    if link.count("/") <= 4:
        return True

    # Or keyword match
    return any(
        keyword in link.lower()
        for keyword in KEYWORDS
    )