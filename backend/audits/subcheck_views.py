
import logging
import secrets
from urllib.parse import quote

import requests

from django.conf import settings

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from audits.models import Audit

from checklists.services.consent_scanner_client import (
    fetch_consent_scanner_steps,
    ConsentScannerAPIError,
)

from checklists.services.subcheck_rule_engine import (
    save_automated_subcheck_results,
)

from checklists.services.breach_subcheck_rule_engine import (
    save_breach_automated_subcheck_results,
)


logger = logging.getLogger(__name__)


# =========================================================
# CONSENT MANAGEMENT CALLBACK
# Existing integration - kept unchanged
# =========================================================

class ConsentSubCheckCompletionCallbackAPIView(APIView):
    """
    Internal callback called by Consent Management
    after a scanner audit has completed.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):

        # DEVELOPMENT ONLY:
        # Allow unauthenticated callback requests from localhost
        # when Django DEBUG=True.
        remote_addr = request.META.get("REMOTE_ADDR", "")

        is_local_development = (
            settings.DEBUG
            and remote_addr in ("127.0.0.1", "::1")
        )

        if not is_local_development:
            expected_secret = getattr(
                settings,
                "CONSENT_CALLBACK_SECRET",
                "",
            )

            received_secret = request.headers.get(
                "X-DPACOMPASS-CALLBACK-TOKEN",
                "",
            )

            if (
                not expected_secret
                or not received_secret
                or not secrets.compare_digest(
                    str(expected_secret),
                    str(received_secret),
                )
            ):
                return Response(
                    {
                        "success": False,
                        "message": "Invalid callback authentication.",
                    },
                    status=status.HTTP_401_UNAUTHORIZED,
                )

        public_audit_id = request.data.get("public_audit_id")

        if not public_audit_id:
            return Response(
                {
                    "success": False,
                    "message": "public_audit_id is required.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            audit = Audit.objects.select_related(
                "application",
                "application__type",
                "auditor",
            ).get(
                public_audit_id=public_audit_id
            )

        except Audit.DoesNotExist:
            return Response(
                {
                    "success": False,
                    "message": "DPACOMPASS audit not found.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            scanner_data = fetch_consent_scanner_steps(
                public_audit_id=public_audit_id
            )

            result = save_automated_subcheck_results(
                audit=audit,
                scanner_data=scanner_data,
            )

            return Response(
                {
                    "success": True,
                    "message": "Automated SubCheck evaluation completed.",
                    "data": result,
                },
                status=status.HTTP_200_OK,
            )

        except ConsentScannerAPIError as exc:
            logger.exception(
                "Consent scanner data unavailable for %s",
                public_audit_id,
            )

            return Response(
                {
                    "success": False,
                    "message": str(exc),
                    "retryable": True,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        except Exception:
            logger.exception(
                "Consent SubCheck evaluation failed for %s",
                public_audit_id,
            )

            return Response(
                {
                    "success": False,
                    "message": "Consent SubCheck evaluation failed.",
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


# =========================================================
# BREACH MANAGEMENT CALLBACK
# New integration
# =========================================================

class BreachSubCheckCompletionCallbackAPIView(APIView):
    """
    Internal callback called by Breach Management
    after a security scan has completed.

    Workflow:
        1. Receive public_audit_id.
        2. Fetch technical JSON from Breach Management.
        3. Fetch applicable SubChecks from DPACOMPASS DB.
        4. Apply DPACOMPASS evidence-mapping rules.
        5. Store technical evidence in breach_evidence.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):

        # -------------------------------------------------
        # 1. Authenticate Breach Management callback
        # -------------------------------------------------

        expected_secret = getattr(
            settings,
            "BREACH_CALLBACK_SECRET",
            "",
        )

        received_secret = request.headers.get(
            "X-DPACOMPASS-CALLBACK-TOKEN",
            "",
        )

        if (
            not expected_secret
            or not received_secret
            or not secrets.compare_digest(
                str(expected_secret),
                str(received_secret),
            )
        ):
            return Response(
                {
                    "success": False,
                    "message": "Invalid callback authentication.",
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )

        # -------------------------------------------------
        # 2. Validate public audit ID
        # -------------------------------------------------

        public_audit_id = request.data.get(
            "public_audit_id"
        )

        if not public_audit_id:
            return Response(
                {
                    "success": False,
                    "message": "public_audit_id is required.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # -------------------------------------------------
        # 3. Find DPACOMPASS audit
        # -------------------------------------------------

        try:
            audit = Audit.objects.select_related(
                "application",
                "application__type",
                "auditor",
            ).get(
                public_audit_id=public_audit_id
            )

        except Audit.DoesNotExist:
            return Response(
                {
                    "success": False,
                    "message": "DPACOMPASS audit not found.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        # -------------------------------------------------
        # 4. Fetch technical JSON from Breach Management
        # -------------------------------------------------

        breach_base_url = getattr(
            settings,
            "BREACH_MANAGEMENT_URL",
            "",
        )

        if not breach_base_url:
            logger.error(
                "BREACH_MANAGEMENT_URL is not configured."
            )

            return Response(
                {
                    "success": False,
                    "message": "Breach Management URL is not configured.",
                    "retryable": False,
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        encoded_audit_id = quote(
            str(public_audit_id),
            safe="",
        )

        endpoint = (
            f"{breach_base_url.rstrip('/')}"
            f"/api/scanner/webscan/{encoded_audit_id}/"
        )

        try:
            response = requests.get(
                endpoint,
                timeout=(5, 60),
            )

            # Temporary upstream failures can be retried.
            if response.status_code >= 500:
                return Response(
                    {
                        "success": False,
                        "message": (
                            "Breach Management service is temporarily "
                            "unavailable."
                        ),
                        "retryable": True,
                    },
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )

            if response.status_code == 404:
                return Response(
                    {
                        "success": False,
                        "message": (
                            "Breach Management scan result was not found."
                        ),
                        "retryable": False,
                    },
                    status=status.HTTP_404_NOT_FOUND,
                )

            if not response.ok:
                return Response(
                    {
                        "success": False,
                        "message": (
                            "Unable to fetch Breach Management scan result."
                        ),
                        "upstream_status": response.status_code,
                        "retryable": False,
                    },
                    status=status.HTTP_502_BAD_GATEWAY,
                )

            try:
                scanner_data = response.json()

            except ValueError:
                logger.error(
                    "Invalid JSON received from Breach Management "
                    "for audit %s",
                    public_audit_id,
                )

                return Response(
                    {
                        "success": False,
                        "message": (
                            "Breach Management returned invalid JSON."
                        ),
                        "retryable": False,
                    },
                    status=status.HTTP_502_BAD_GATEWAY,
                )

        except requests.RequestException:
            logger.exception(
                "Unable to connect to Breach Management for audit %s",
                public_audit_id,
            )

            return Response(
                {
                    "success": False,
                    "message": (
                        "Unable to connect to Breach Management."
                    ),
                    "retryable": True,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        # -------------------------------------------------
        # 5. Evaluate technical evidence using DPACOMPASS
        # -------------------------------------------------

        try:
            result = save_breach_automated_subcheck_results(
                audit=audit,
                scanner_data=scanner_data,
            )

            logger.info(
                "Breach SubCheck evidence saved for audit %s. "
                "Evaluated: %s, Created: %s, Updated: %s",
                public_audit_id,
                result.get("evaluated_count"),
                result.get("created_count"),
                result.get("updated_evidence_count"),
            )

            return Response(
                {
                    "success": True,
                    "message": (
                        "Breach Management technical evidence "
                        "successfully processed."
                    ),
                    "data": result,
                },
                status=status.HTTP_200_OK,
            )

        except (ValueError, TypeError) as exc:
            logger.warning(
                "Invalid Breach Management response for audit %s: %s",
                public_audit_id,
                str(exc),
            )

            return Response(
                {
                    "success": False,
                    "message": str(exc),
                    "retryable": False,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        except Exception:
            logger.exception(
                "Breach SubCheck evaluation failed for audit %s",
                public_audit_id,
            )

            return Response(
                {
                    "success": False,
                    "message": (
                        "Breach Management SubCheck evaluation failed."
                    ),
                    "retryable": True,
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
