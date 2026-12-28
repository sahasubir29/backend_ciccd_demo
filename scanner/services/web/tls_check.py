import ssl
import socket

from datetime import datetime

from scanner.services.web.web import (
    fetch_url
)


def tls_check(target):

    result = {

        "scanner": "tls_check",

        "status": "pass",

        "findings": {

            "https_enabled": False,

            "hsts_enabled": False,

            "redirect_count": 0,

            "redirects": [],

            "errors": [],

            "final_url": None,

            "tls_version": None,

            "cipher_suite": None,

            "encryption_strength": None,

            "certificate_issuer": None,

            "certificate_subject": None,

            "certificate_valid_from": None,

            "certificate_valid_till": None,

            "certificate_expiry_days": None,

            "score": 0,

            "max_score": 5,

            "grade": "FAIL",

            "dpdp_mapping": [],

            "auditor_evidence": {},

            "technical_evidence": {}
        },

        "issues": []
    }

    findings = result["findings"]

    issues = result["issues"]

    def update_auditor_evidence(conclusion=None):

        findings["auditor_evidence"] = {

            "assessment_result":
                findings["grade"],

            "result_status":
                result["status"],

            "score": {

                "obtained":
                    findings["score"],

                "maximum":
                    findings["max_score"],

                "grade":
                    findings["grade"]
            },

            "issue_count":
                len(issues),

            "issues_found":
                len(issues) > 0,

            "issue_summary":
                [
                    issue.get(
                        "title",
                        "Issue"
                    )
                    for issue in issues
                ],

            "error_count":
                len(findings["errors"]),

            "errors_found":
                len(findings["errors"]) > 0,

            "evidence": {

                "final_url":
                    findings["final_url"],

                "https_enabled":
                    findings["https_enabled"],

                "hsts_enabled":
                    findings["hsts_enabled"],

                "tls_version":
                    findings["tls_version"],

                "certificate_valid_till":
                    findings["certificate_valid_till"],

                "certificate_expiry_days":
                    findings["certificate_expiry_days"]
            },

            "redirects": {

                "redirect_count":
                    findings["redirect_count"]
            },

            "conclusion":
                conclusion
        }

    # ==========================================
    # HTTPS + HSTS CHECK
    # ==========================================

    try:

        response = fetch_url(
            target,
            timeout=10
        )

        findings["https_enabled"] = (
            response.url.startswith(
                "https://"
            )
        )

        redirects = []

        for redirect in response.history:

            redirects.append({

                "status_code":
                    redirect.status_code,

                "redirect_url":
                    redirect.url
            })

        findings["redirect_count"] = (
            len(redirects)
        )

        findings["redirects"] = redirects

        findings["final_url"] = (
            response.url
        )

        hsts = response.headers.get(
            "Strict-Transport-Security"
        )

        findings["hsts_enabled"] = bool(
            hsts
        )

        if not hsts:

            issues.append({

                "severity": "medium",

                "title":
                    "HSTS header missing",

                "recommendation":
                    "Enable Strict-Transport-Security."
            })

    except Exception as e:

        result["status"] = "fail"

        findings["errors"].append(
            str(e)
        )

        issues.append({

            "severity": "high",

            "title":
                "HTTPS validation failed",

            "recommendation":
                str(e)
        })

        update_auditor_evidence(
            "TLS validation could not be completed because "
            "the website was not reachable over HTTPS."
        )

        return result

    # ==========================================
    # TLS SOCKET CHECK
    # ==========================================

    hostname = (

        target
        .replace("https://", "")
        .replace("http://", "")
        .split("/")[0]
    )

    try:

        context = ssl.create_default_context()

        with socket.create_connection(
            (hostname, 443),
            timeout=10
        ) as sock:

            with context.wrap_socket(
                sock,
                server_hostname=hostname
            ) as ssock:

                tls_version = ssock.version()

                findings["tls_version"] = (
                    tls_version
                )

                # ==========================
                # Cipher Suite Detection
                # ==========================

                cipher = ssock.cipher()

                if cipher:

                    findings["cipher_suite"] = (
                        cipher[0]
                    )

                    cipher_bits = (
                        cipher[2]
                    )

                    if cipher_bits >= 256:

                        findings[
                            "encryption_strength"
                        ] = "Strong"

                    elif cipher_bits >= 128:

                        findings[
                            "encryption_strength"
                        ] = "Acceptable"

                    else:

                        findings[
                            "encryption_strength"
                        ] = "Weak"

                        issues.append({

                            "severity": "high",

                            "title":
                                "Weak encryption strength",

                            "recommendation":
                                "Use 128-bit or 256-bit encryption."
                        })

                cert = ssock.getpeercert()

                issuer = dict(
                    x[0]
                    for x in cert["issuer"]
                )

                findings[
                    "certificate_issuer"
                ] = issuer.get(
                    "organizationName"
                )

                subject = dict(
                    x[0]
                    for x in cert["subject"]
                )

                findings[
                    "certificate_subject"
                ] = subject.get(
                    "commonName"
                )

                findings[
                    "certificate_valid_from"
                ] = cert["notBefore"]

                findings[
                    "certificate_valid_till"
                ] = cert["notAfter"]

                expiry_datetime = (
                    datetime.strptime(
                        cert["notAfter"],
                        "%b %d %H:%M:%S %Y %Z"
                    )
                )

                days_left = (
                    expiry_datetime
                    - datetime.utcnow()
                ).days

                findings[
                    "certificate_expiry_days"
                ] = days_left

                weak_versions = [
                    "TLSv1",
                    "TLSv1.1",
                    "SSLv3"
                ]

                if tls_version in weak_versions:

                    issues.append({

                        "severity": "high",

                        "title":
                            f"Weak TLS version {tls_version}",

                        "recommendation":
                            "Use TLS 1.2 or TLS 1.3."
                    })

                if days_left < 30:

                    issues.append({

                        "severity": "medium",

                        "title":
                            "Certificate expiring soon",

                        "recommendation":
                            "Renew SSL certificate."
                    })

    except Exception as e:

        result["status"] = "fail"

        findings["errors"].append(
            str(e)
        )

        issues.append({

            "severity": "high",

            "title":
                "TLS validation failed",

            "recommendation":
                str(e)
        })

        update_auditor_evidence(
            "TLS validation failed because the certificate "
            "or TLS connection could not be verified."
        )

        return result

    # ==========================================
    # SCORE CALCULATION
    # ==========================================

    score = 0

    if findings["https_enabled"]:
        score += 1

    if findings["hsts_enabled"]:
        score += 1

    if findings["tls_version"] in [
        "TLSv1.2",
        "TLSv1.3"
    ]:
        score += 1

    if (
        findings["certificate_expiry_days"]
        and findings["certificate_expiry_days"] > 30
    ):
        score += 1

    if findings["encryption_strength"] in [
        "Strong",
        "Acceptable"
    ]:
        score += 1

    findings["score"] = score
    findings["max_score"] = 5

    # ==========================================
    # PASS / PARTIAL / FAIL
    # ==========================================

    if score == 5:

        findings["grade"] = "PASS"

    elif score >= 3:

        findings["grade"] = "PARTIAL"

    else:

        findings["grade"] = "FAIL"

    # ==========================================
    # DPDP CONTROL MAPPING
    # ==========================================

    findings["dpdp_mapping"] = [

        {
            "control":
                "Data In Transit Encryption",

            "requirement":
                "HTTPS/TLS Enabled",

            "status":
                "PASS"
                if findings["https_enabled"]
                else "FAIL"
        },

        {
            "control":
                "Secure Communication",

            "requirement":
                "TLS 1.2 or Higher",

            "status":
                "PASS"
                if findings["tls_version"]
                in ["TLSv1.2", "TLSv1.3"]
                else "FAIL"
        },

        {
            "control":
                "Transport Security Enforcement",

            "requirement":
                "HSTS Enabled",

            "status":
                "PASS"
                if findings["hsts_enabled"]
                else "FAIL"
        },

        {
            "control":
                "Certificate Management",

            "requirement":
                "Certificate Not Expiring Soon",

            "status":
                "PASS"
                if findings["certificate_expiry_days"]
                and findings["certificate_expiry_days"] > 30
                else "FAIL"
        }
    ]

    # ==========================================
    # TECHNICAL EVIDENCE
    # ==========================================

    findings["technical_evidence"] = {

        "https_enabled":
            findings["https_enabled"],

        "tls_version":
            findings["tls_version"],

        "cipher_suite":
            findings["cipher_suite"],

        "encryption_strength":
            findings["encryption_strength"],

        "certificate_valid_till":
            findings["certificate_valid_till"],

        "certificate_expiry_days":
            findings["certificate_expiry_days"],

        "hsts_enabled":
            findings["hsts_enabled"]
    }

    # ==========================================
    # OVERALL STATUS
    # ==========================================

    if findings["grade"] == "PASS":

        result["status"] = "pass"

    elif findings["grade"] == "PARTIAL":

        result["status"] = "warning"

    else:

        result["status"] = "fail"

    # ==========================================
    # AUDITOR EVIDENCE
    # ==========================================

    if findings["grade"] == "PASS":

        conclusion = (
            "TLS configuration is secure and supports "
            "protected data transmission."
        )

    elif findings["grade"] == "PARTIAL":

        conclusion = (
            "TLS is available but some controls require "
            "improvement."
        )

    else:

        conclusion = (
            "TLS protection is insufficient."
        )

    update_auditor_evidence(
        conclusion
    )

    return result
