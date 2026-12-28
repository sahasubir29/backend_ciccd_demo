from scanner.services.web.https_check import (
    https_check
)

from scanner.services.web.security_headers_check import (
    security_headers_check
)
from scanner.services.web.tls_check import (
    tls_check
)
from scanner.services.web.cookie_security_check import (
    cookie_security_check
)
from scanner.services.web.privacy_policy_check import (
    privacy_policy_check
)
from scanner.services.web.personal_data_discovery_check import (
    personal_data_discovery_check
)
from scanner.services.web.consent_check import (
    consent_check
)

SCANNERS = {

    "https_check": https_check,
    "security_headers_check": security_headers_check,
    "tls_check": tls_check,
    "cookie_security_check": cookie_security_check,
    "privacy_policy_check": privacy_policy_check,
    "personal_data_discovery_check": personal_data_discovery_check,
    "consent_check": consent_check,
}
