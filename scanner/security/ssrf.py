import ipaddress
import socket
from urllib.parse import urlparse

from django.conf import settings


class UnsafeTargetError(ValueError):
    pass


def validate_scan_url(url):
    if not url:
        raise UnsafeTargetError("Target URL is required.")

    url = url.strip()

    if "://" not in url:
        url = f"https://{url}"

    parsed = urlparse(url)

    if parsed.scheme not in {"http", "https"}:
        raise UnsafeTargetError("Only HTTP and HTTPS URLs are allowed.")

    if parsed.username or parsed.password:
        raise UnsafeTargetError(
            "URLs containing credentials are not allowed."
        )

    if not parsed.hostname:
        raise UnsafeTargetError("Invalid target hostname.")

    try:
        port = parsed.port
    except ValueError as exc:
        raise UnsafeTargetError("Invalid target port.") from exc

    effective_port = port or (
        443 if parsed.scheme == "https" else 80
    )

    if effective_port not in {80, 443}:
        raise UnsafeTargetError(
            "Only ports 80 and 443 are allowed."
        )

    try:
        addresses = socket.getaddrinfo(
            parsed.hostname,
            effective_port,
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror as exc:
        raise UnsafeTargetError(
            "Target hostname could not be resolved."
        ) from exc

    allow_private = getattr(
        settings,
        "SCANNER_ALLOW_PRIVATE_TARGETS",
        False,
    )

    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])

        if not ip.is_global and not allow_private:
            raise UnsafeTargetError(
                "Private, local, or reserved targets are not allowed."
            )

    return url