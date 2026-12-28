from rest_framework.views import APIView

from rest_framework.response import Response

from rest_framework import status
from rest_framework.permissions import AllowAny
from scanner.models import (
    Scanner,
    ScanJob
)
from scanner.security.ssrf import (
    UnsafeTargetError,
    validate_scan_url,
)
from scanner.tasks import (
    process_scan_job
)

from audits.models import Audit


import time


DATA_BREACH_SCANNERS = [
    "https_check",
    "tls_check",
    "security_headers_check",
    "cookie_security_check",
    "privacy_policy_check",
]



class ConsentAuditListAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        audits = (
            Audit.objects
            .filter(status=Audit.Status.ASSIGNED)
            .select_related(
                "application",
                "application__type",
                "auditor",
            )
            .order_by("-created_at")
        )

        pending = []

        for audit in audits:
            application = audit.application

            if not application:
                continue

            if not application.type:
                continue

            if application.type.name.lower() != "web application":
                continue

            if not application.url:
                continue

            pending.append({
                "audit_id": audit.id,
                "application_id": application.id,
                "application_name": application.name,
                "application_type": application.type.name,
                "auditor_name": (
                    audit.auditor.username
                    if audit.auditor
                    else None
                ),
                "url": application.url,
                "audit_status": audit.status,
                "created_at": audit.created_at,
            })

        return Response(
            {
                "status": "success",
                "pending": pending,
                "running": [],
                "scanned": [],
            },
            status=status.HTTP_200_OK,
        )
class DataBreachScanResultsAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def format_result_for_api(self, result):

        if not isinstance(result, dict):
            return result

        findings = result.get(
            "findings",
            {}
        )

        return findings.get(
            "auditor_evidence",
            {}
        )

    def get(self, request, audit_id):

        try:
            audit = (
                Audit.objects
                .select_related("application")
                .get(id=audit_id)
            )

        except Audit.DoesNotExist:
            return Response(
                {
                    "status": "error",
                    "message": "Audit not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        jobs = (
            ScanJob.objects
            .filter(
                audit_id=audit.id,
                scanner__scanner_key__in=DATA_BREACH_SCANNERS,
            )
            .select_related("scanner")
            .order_by("scanner__scanner_key")
        )

        results = []

        for job in jobs:

            results.append(
                {
                    "scanner": job.scanner.scanner_key,
                    "job_id": job.id,
                    "status": job.status,
                    "result": (
                        self.format_result_for_api(
                            job.result
                        )
                        if job.status == "COMPLETED"
                        else None
                    ),
                    "error_message": job.error_message,
                    "completed_at": job.completed_at,
                }
            )

        return Response(
            {
                "status": "success",
                "audit_id": audit.id,
                "application": {
                    "id": audit.application.id,
                    "name": audit.application.name,
                    "url": audit.application.url,
                },
                "results": results,
            },
            status=status.HTTP_200_OK,
        )

    
class DataBreachAuditListAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get_scan_status(self, jobs):
        if not jobs:
            return "pending"

        statuses = [job.status for job in jobs]

        if any(status == "FAILED" for status in statuses):
            return "failed"

        if any(
            status in ["PENDING", "RUNNING"]
            for status in statuses
        ):
            return "running"

        if all(
            status == "COMPLETED"
            for status in statuses
        ):
            return "completed"

        return "pending"

    def get(self, request):
        audits = (
            Audit.objects
            .filter(status=Audit.Status.ASSIGNED)
            .select_related(
                "application",
                "application__type",
                "auditor",
            )
            .order_by("-created_at")
        )

        pending = []
        scanned = []

        for audit in audits:
            application = audit.application

            if not application:
                continue

            if not application.url:
                continue

            jobs = list(
                ScanJob.objects
                .filter(
                    audit_id=audit.id,
                    scanner__scanner_key__in=DATA_BREACH_SCANNERS,
                )
                .select_related("scanner")
            )

            scan_status = self.get_scan_status(jobs)

            scanner_status = {}

            for job in jobs:
                scanner_status[job.scanner.scanner_key] = {
                    "job_id": job.id,
                    "status": job.status,
                    "error_message": job.error_message,
                    "completed_at": job.completed_at,
                }

            data = {
                "audit_id": audit.id,
                "application_id": application.id,
                "application_name": application.name,
                "application_type": (
                    application.type.name
                    if application.type
                    else None
                ),
                "auditor_name": (
                    audit.auditor.username
                    if audit.auditor
                    else None
                ),
                "url": application.url,
                "audit_status": audit.status,
                "scan_status": scan_status,
                "scanner_status": scanner_status,
                "created_at": audit.created_at,
            }

            if scan_status == "completed":
                scanned.append(data)
            else:
                pending.append(data)

        return Response(
            {
                "status": "success",
                "pending": pending,
                "scanned": scanned,
            },
            status=status.HTTP_200_OK,
        )


class StartDataBreachScanAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, audit_id):

        try:
            audit = (
                Audit.objects
                .select_related("application")
                .get(id=audit_id)
            )
        except Audit.DoesNotExist:
            return Response(
                {
                    "status": "error",
                    "message": "Audit not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        if audit.status != Audit.Status.ASSIGNED:
            return Response(
                {
                    "status": "error",
                    "message": (
                        "Data Breach scan can only be started "
                        "for an assigned audit."
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        application = audit.application

        if not application:
            return Response(
                {
                    "status": "error",
                    "message": "Application not found for this audit.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not application.url:
            return Response(
                {
                    "status": "error",
                    "message": (
                        "This application does not have "
                        "a website URL."
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            target = validate_scan_url(application.url)
        except UnsafeTargetError as exc:
            return Response(
                {
                    "status": "error",
                    "message": str(exc),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        scanners = Scanner.objects.filter(
            scanner_key__in=DATA_BREACH_SCANNERS,
            is_active=True,
        )

        scanner_map = {
            scanner.scanner_key: scanner
            for scanner in scanners
        }

        created_jobs = []
        existing_jobs = []

        for scanner_key in DATA_BREACH_SCANNERS:

            scanner = scanner_map.get(scanner_key)

            if not scanner:
                continue

            existing_job = (
                ScanJob.objects
                .filter(
                    audit_id=audit.id,
                    scanner=scanner,
                )
                .order_by("-created_at")
                .first()
            )

            if existing_job:
                existing_jobs.append(
                    {
                        "scanner": scanner_key,
                        "job_id": existing_job.id,
                        "status": existing_job.status,
                        "error_message": existing_job.error_message,
                    }
                )
                continue

            job = ScanJob.objects.create(
                scanner=scanner,
                audit_id=audit.id,
                url=target,
                status="PENDING",
            )

            process_scan_job.delay(
                job.id,
                {},
            )

            created_jobs.append(
                {
                    "scanner": scanner_key,
                    "job_id": job.id,
                    "status": job.status,
                }
            )

        return Response(
            {
                "status": "success",
                "message": "Data Breach scans queued successfully.",
                "audit_id": audit.id,
                "created_jobs": created_jobs,
                "existing_jobs": existing_jobs,
            },
            status=status.HTTP_202_ACCEPTED,
        )


class CreateScanView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        scanner_key = request.data.get("scanner_key")
        target = request.data.get("target")
        audit_id = request.data.get("audit_id")

        scanner_options = request.data.get(
            "scanner_options",
            {},
        )

        auth_options = request.data.get("auth")

        if not isinstance(scanner_options, dict):
            scanner_options = {}

        # =====================================
        # BASIC VALIDATION
        # =====================================

        if not scanner_key:
            return Response(
                {
                    "status": "error",
                    "message": "scanner_key is required",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not target:
            return Response(
                {
                    "status": "error",
                    "message": "target is required",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not audit_id:
            return Response(
                {
                    "status": "error",
                    "message": "audit_id is required",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # =====================================
        # PUBLIC SCANNER CREDENTIAL RESTRICTION
        # =====================================

        if auth_options:
            return Response(
                {
                    "status": "error",
                    "message": (
                        "Authenticated scans are not available "
                        "through the public scanner."
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # =====================================
        # SSRF TARGET VALIDATION
        # =====================================

        try:
            target = validate_scan_url(target)

        except UnsafeTargetError as exc:
            return Response(
                {
                    "status": "error",
                    "message": str(exc),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # =====================================
        # GET SCANNER
        # =====================================

        try:
            scanner = Scanner.objects.get(
                scanner_key=scanner_key,
                is_active=True,
            )

        except Scanner.DoesNotExist:
            return Response(
                {
                    "status": "error",
                    "message": "Scanner not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        # =====================================
        # CHECK EXISTING JOB
        # =====================================

        existing_job = (
            ScanJob.objects.filter(
                audit_id=audit_id,
                scanner=scanner,
            )
            .order_by("-created_at")
            .first()
        )

        if existing_job:
            return Response(
                {
                    "status": "already_exists",
                    "message": (
                        "Scanner response already exists "
                        "for this audit"
                    ),
                    "scanner": scanner.scanner_key,
                    "scan_status": existing_job.status,
                    "result": existing_job.result,
                    "error_message": existing_job.error_message,
                    "can_rerun": False,
                },
                status=status.HTTP_200_OK,
            )

        # =====================================
        # CREATE JOB
        # =====================================

        job = ScanJob.objects.create(
            scanner=scanner,
            audit_id=audit_id,
            url=target,
            status="PENDING",
        )

        # =====================================
        # SEND TO CELERY
        # =====================================

        process_scan_job.delay(
            job.id,
            scanner_options,
        )

        return Response(
            {
                "status": "success",
                "message": "Scan queued successfully",
                "scanner": scanner.scanner_key,
                "scan_status": job.status,
                "result": None,
                "error_message": None,
                "can_rerun": False,
            },
            status=status.HTTP_202_ACCEPTED,
        )

class ScanStatusView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    def format_result_for_api(self, result):

        if not isinstance(result, dict):

            return result

        if result.get("scanner") not in [
            "https_check",
            "tls_check",
            "security_headers_check",
            "cookie_security_check",
            "privacy_policy_check",
            "personal_data_discovery_check",
            "consent_check"
        ]:

            return result

        findings = result.get(
            "findings",
            {}
        )

        return findings.get(
            "auditor_evidence",
            {}
        )

    def get(self, request, job_id):

        try:

            job = ScanJob.objects.get(
                id=job_id
            )

            return Response({

                "job_id": job.id,

                "status": job.status,

                "result": self.format_result_for_api(
                    job.result
                ),

                "error_message":
                    job.error_message
            })

        except ScanJob.DoesNotExist:

            return Response({

                "status": "error",

                "message":
                    "Job not found"

            }, status=404)


class ScannerListView(APIView):
    #permission_classes = [IsAuthenticated]
    authentication_classes = []
    permission_classes = [AllowAny]
    def get(self, request):
        scanners = Scanner.objects.filter(
            is_active=True
        ).order_by("name")

        data = []

        for scanner in scanners:
            data.append({
                "id": scanner.id,
                "name": scanner.name,
                "scanner_key": scanner.scanner_key,
                "description": scanner.description,
                "is_active": scanner.is_active,
            })

        return Response(
            {
                "status": "success",
                "message": "Scanners fetched successfully",
                "data": data
            },
            status=status.HTTP_200_OK
        )



class ConsentAuditListAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get_scan_status(self, jobs):
        if not jobs:
            return "pending"

        statuses = [job.status for job in jobs]

        if any(status == "FAILED" for status in statuses):
            return "failed"

        if any(
            status in ["PENDING", "RUNNING"]
            for status in statuses
        ):
            return "running"

        if all(
            status == "COMPLETED"
            for status in statuses
        ):
            return "completed"

        return "pending"

    def get(self, request):
        audits = (
            Audit.objects
            .filter(status=Audit.Status.ASSIGNED)
            .select_related(
                "application",
                "application__type",
                "auditor",
            )
            .order_by("-created_at")
        )

        pending = []
        running = []
        scanned = []

        for audit in audits:
            application = audit.application

            if not application:
                continue

            # Only Web Applications
            if not application.type:
                continue

            if application.type.name.lower() != "web application":
                continue

            # Consent scanner requires a website URL
            if not application.url:
                continue

            # We will add the Consent scanner keys here
            # once confirmed.
            jobs = list(
                ScanJob.objects
                .filter(
                    audit_id=audit.id,
                    scanner__scanner_key__in=CONSENT_SCANNERS,
                )
                .select_related("scanner")
            )

            scan_status = self.get_scan_status(jobs)

            scanner_status = {}

            for job in jobs:
                scanner_status[job.scanner.scanner_key] = {
                    "job_id": job.id,
                    "status": job.status,
                    "error_message": job.error_message,
                    "completed_at": job.completed_at,
                }

            data = {
                "audit_id": audit.id,
                "application_id": application.id,
                "application_name": application.name,
                "application_type": (
                    application.type.name
                    if application.type
                    else None
                ),
                "auditor_name": (
                    audit.auditor.username
                    if audit.auditor
                    else None
                ),
                "url": application.url,
                "audit_status": audit.status,
                "scan_status": scan_status,
                "scanner_status": scanner_status,
                "created_at": audit.created_at,
            }

            if scan_status == "completed":
                scanned.append(data)

            elif scan_status == "running":
                running.append(data)

            else:
                pending.append(data)

        return Response(
            {
                "status": "success",
                "pending": pending,
                "running": running,
                "scanned": scanned,
            },
            status=status.HTTP_200_OK,
        )