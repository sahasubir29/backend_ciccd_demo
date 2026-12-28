
from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from checklists.models import AuditReport
from rest_framework import status
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db.models import Q
from users.permissions import IsAdmin
from users.models import User
from applications.models import Application
from scanner.models import ScanJob, ScanFinding

from .models import Audit
from .serializers import AuditSerializer
from .services import AuditWorkflowError, AuditWorkflowService

import requests

# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------

def get_role_name(user):
    role = getattr(user, "role", None)
    role_name = getattr(role, "name", None)

    if not role_name:
        return None

    return role_name.lower()


def is_admin(user):
    return get_role_name(user) == "admin"


def format_datetime(value):
    if not value:
        return None

    return value.strftime("%d %b %Y, %I:%M %p")


def user_basic_data(user):
    if not user:
        return None

    return {
        "id": user.id,
        "username": user.username,
        "name": f"{user.first_name} {user.last_name}".strip(),
    }


def application_basic_data(application):
    if not application:
        return None

    return {
        "id": application.id,
        "name": application.name,
        "type": application.type.name if application.type else None,
        "url": application.url,
        "environment": application.environment,
        "version": application.version,
        "status": application.status,
    }


def workflow_error_response(exc):
    payload = {
        "error": exc.message,
        "code": exc.code,
    }

    if exc.details:
        payload["data"] = exc.details

    return Response(
        payload,
        status=exc.status_code,
    )


# -----------------------------------------------------------------------------
# Admin assigns audit to auditor
# -----------------------------------------------------------------------------

class AssignAuditAPIView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request):
        application_id = request.data.get("application_id")
        auditor_id = request.data.get("auditor_id")
        audit_deadline = request.data.get("audit_deadline")

        if not application_id:
            return Response(
                {"error": "application_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not auditor_id:
            return Response(
                {"error": "auditor_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not audit_deadline:
            return Response(
                {"error": "audit_deadline is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            audit = AuditWorkflowService.assign_audit(
                application_id=application_id,
                auditor_id=auditor_id,
                assigned_by=request.user,
                audit_deadline=audit_deadline,
            )
        except Application.DoesNotExist:
            return Response(
                {"error": "Application not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except User.DoesNotExist:
            return Response(
                {"error": "Auditor not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except AuditWorkflowError as exc:
            return workflow_error_response(exc)

        return Response(
            {
                "message": (
                    "Audit assignment sent to the auditor "
                    "for acceptance."
                ),
                "data": {
                    "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                    "application_id": audit.application_id,
                    "auditor_id": audit.auditor_id,
                    "assigned_by_id": audit.assigned_by_id,
                    "status": audit.status,
                    "application_status": audit.application.status,
                    "audit_deadline": (
                        audit.audit_deadline.isoformat()
                        if audit.audit_deadline
                        else None
                    ),
                },
            },
            status=status.HTTP_201_CREATED,
        )

class PendingAuditAssignmentsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        role = get_role_name(request.user)

        if role == "admin":
            audits = Audit.objects.filter(
                status=Audit.Status.PENDING_ACCEPTANCE
            )

        elif role == "auditor":
            audits = Audit.objects.filter(
                auditor=request.user,
                status=Audit.Status.PENDING_ACCEPTANCE,
            )

        else:
            return Response(
                {
                    "error": (
                        "Only administrators and auditors can "
                        "view pending audit assignments."
                    ),
                    "code": "not_authorized",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        audits = (
            audits
            .select_related(
                "application",
                "application__type",
                "auditor",
                "assigned_by",
            )
            .order_by("-created_at")
        )

        serializer = AuditSerializer(
            audits,
            many=True,
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )
    
class AcceptAuditAssignmentAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, audit_id):
        try:
            audit = AuditWorkflowService.accept_assignment(
                audit_id=audit_id,
                actor=request.user,
            )

        except Audit.DoesNotExist:
            return Response(
                {
                    "error": "Audit assignment not found.",
                    "code": "audit_not_found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        except AuditWorkflowError as exc:
            return workflow_error_response(exc)

        return Response(
            {
                "message": (
                    "Audit assignment accepted successfully."
                ),
                "data": {
                    "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                    "application_id": audit.application_id,
                    "auditor_id": audit.auditor_id,
                    "status": audit.status,
                    "application_status": (
                        audit.application.status
                    ),
                    "audit_deadline": (
                        audit.audit_deadline.isoformat()
                        if audit.audit_deadline
                        else None
                    ),
                    "responded_at": format_datetime(
                        audit.assignment_responded_at
                    ),
                },
            },
            status=status.HTTP_200_OK,
        )
class RejectAuditAssignmentAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, audit_id):
        reason = request.data.get("reason")

        try:
            audit = AuditWorkflowService.reject_assignment(
                audit_id=audit_id,
                actor=request.user,
                reason=reason,
            )

        except Audit.DoesNotExist:
            return Response(
                {
                    "error": "Audit assignment not found.",
                    "code": "audit_not_found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        except AuditWorkflowError as exc:
            return workflow_error_response(exc)

        return Response(
            {
                "message": "Audit assignment rejected.",
                "data": {
                    "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                    "application_id": audit.application_id,
                    "auditor_id": audit.auditor_id,
                    "status": audit.status,
                    "application_status": (
                        audit.application.status
                    ),
                    "rejection_reason": (
                        audit.assignment_rejection_reason
                    ),
                    "responded_at": format_datetime(
                        audit.assignment_responded_at
                    ),
                },
            },
            status=status.HTTP_200_OK,
        )
class DeclinedAuditAssignmentsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        role = get_role_name(user)

        if role == "admin":
            # Admin sees all rejected audit assignments
            audits = Audit.objects.filter(
                status=Audit.Status.DECLINED
            )

        elif role == "auditor":
            # Auditor sees only assignments rejected by them
            audits = Audit.objects.filter(
                auditor=user,
                status=Audit.Status.DECLINED,
            )

        else:
            return Response(
                {
                    "error": (
                        "Only administrators and auditors can "
                        "view rejected audit assignments."
                    ),
                    "code": "not_authorized",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        audits = (
            audits
            .select_related(
                "application",
                "application__type",
                "auditor",
                "assigned_by",
            )
            .order_by(
                "-assignment_responded_at",
                "-updated_at",
            )
        )

        serializer = AuditSerializer(
            audits,
            many=True,
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )
# -----------------------------------------------------------------------------
# List assigned audits
# -----------------------------------------------------------------------------

class AssignedAuditListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        role = get_role_name(user)

        if role == "admin":
            audits = Audit.objects.filter(
                status=Audit.Status.ASSIGNED
            )
        elif role == "auditor":
            audits = Audit.objects.filter(
                auditor=user,
                status=Audit.Status.ASSIGNED,
            )
        else:
            audits = Audit.objects.filter(
                application__owner=user,
                status=Audit.Status.ASSIGNED,
            )

        audits = (
            audits
            .select_related(
                "application",
                "application__type",
                "auditor",
                "assigned_by",
            )
            .order_by("-created_at")
        )

        serializer = AuditSerializer(audits, many=True)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------------------------
# Assigned auditor starts audit
# -----------------------------------------------------------------------------

class StartAuditView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, audit_id):
        if get_role_name(request.user) != "auditor":
            return Response(
                {
                    "error": "Only the assigned auditor can start an audit.",
                    "code": "not_authorized",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            audit = AuditWorkflowService.start_audit(
                audit_id=audit_id,
                actor=request.user,
            )
        except Audit.DoesNotExist:
            return Response(
                {"error": "Audit not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except AuditWorkflowError as exc:
            return workflow_error_response(exc)

        return Response(
            {
                "message": "Audit is in progress.",
                "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                "status": audit.status,
                "application_status": audit.application.status,
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------------------------
# List in-progress audits
# -----------------------------------------------------------------------------

class InProgressAuditsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        role = get_role_name(user)

        if role == "admin":
            audits = Audit.objects.filter(
                status=Audit.Status.IN_PROGRESS
            )
        elif role == "auditor":
            audits = Audit.objects.filter(
                auditor=user,
                status=Audit.Status.IN_PROGRESS,
            )
        else:
            audits = Audit.objects.filter(
                application__owner=user,
                status=Audit.Status.IN_PROGRESS,
            )

        audits = (
            audits
            .select_related(
                "application",
                "application__type",
                "auditor",
                "assigned_by",
            )
            .order_by("-updated_at")
        )

        serializer = AuditSerializer(audits, many=True)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )
    

# -----------------------------------------------------------------------------
# Auditor submits completed audit for admin review
# -----------------------------------------------------------------------------

class SendForReviewAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, audit_id):
        try:
            audit = AuditWorkflowService.submit_for_review(
                audit_id=audit_id,
                actor=request.user,
            )
        except Audit.DoesNotExist:
            return Response(
                {"error": "Audit not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except AuditWorkflowError as exc:
            return workflow_error_response(exc)

        return Response(
            {
                "message": "Audit submitted for review successfully.",
                "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                "status": audit.status,
                "application_status": audit.application.status,
                "audit_completed_at": format_datetime(
                    audit.audit_completed_at
                ),
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------------------------
# Admin sees audits completed by auditors
# -----------------------------------------------------------------------------






class CompletedAuditsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user

        # Role is a Role model object, not a string.
        role_obj = getattr(user, "role", None)
        role = (
            getattr(role_obj, "name", "")
            or ""
        ).strip().lower()

        # Allow only admins and auditors.
        if role not in ["admin", "auditor"]:
            return Response(
                {
                    "error": (
                        "Only admins and auditors can view "
                        "completed audits."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # Fetch completed audits.
        audits = Audit.objects.filter(
            status=Audit.Status.AUDIT_COMPLETED
        )

        # Auditors can see only their own completed audits.
        # Admins can see all completed audits.
        if role == "auditor":
            audits = audits.filter(auditor=user)

        audits = (
            audits.select_related(
                "application",
                "application__type",
                "auditor",
            )
            .order_by(
                "-audit_completed_at",
                "-updated_at",
            )
        )

        data = []

        for audit in audits:
            data.append(
                {
                    "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                    "status": audit.status,
                    "auditor": user_basic_data(
                        audit.auditor
                    ),
                    "application": application_basic_data(
                        audit.application
                    ),
                    "audit_completed_at": format_datetime(
                        audit.audit_completed_at
                    ),
                }
            )

        return Response(
            data,
            status=status.HTTP_200_OK,
        )




# -----------------------------------------------------------------------------
# Admin fetches possible reviewers for an audit
# -----------------------------------------------------------------------------

class ReviewerListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, audit_id):
        if not is_admin(request.user):
            return Response(
                {"error": "Only admin can view reviewers."},
                status=status.HTTP_403_FORBIDDEN,
            )

        audit = get_object_or_404(
            Audit.objects.select_related("auditor"),
            id=audit_id,
        )

        reviewers = (
            User.objects
            .filter(role__name__iexact="auditor")
            .exclude(id=audit.auditor_id)
            .order_by("username")
        )

        data = [
            user_basic_data(reviewer)
            for reviewer in reviewers
        ]

        return Response(data, status=status.HTTP_200_OK)


# -----------------------------------------------------------------------------
# Admin assigns reviewer after audit completion
# -----------------------------------------------------------------------------

class AssignReviewerAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, audit_id):
        reviewer_id = request.data.get("reviewer_id")

        if not reviewer_id:
            return Response(
                {"error": "reviewer_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            audit = AuditWorkflowService.assign_reviewer(
                audit_id=audit_id,
                reviewer_id=reviewer_id,
                actor=request.user,
            )
        except Audit.DoesNotExist:
            return Response(
                {"error": "Audit not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except User.DoesNotExist:
            return Response(
                {"error": "Reviewer not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except AuditWorkflowError as exc:
            return workflow_error_response(exc)

        return Response(
            {
                "message": "Reviewer assigned successfully.",
                "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                "reviewer_id": audit.reviewer_id,
                "status": audit.status,
                "application_status": audit.application.status,
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------------------------
# Admin/reviewer sees audits under review
# -----------------------------------------------------------------------------

class UnderReviewAuditsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        role = get_role_name(user)

        if role == "admin":
            audits = Audit.objects.filter(
                status=Audit.Status.UNDER_REVIEW
            )
        elif role == "auditor":
            audits = Audit.objects.filter(
                reviewer=user,
                status=Audit.Status.UNDER_REVIEW,
            )
        else:
            return Response(
                {"error": "Invalid role."},
                status=status.HTTP_403_FORBIDDEN,
            )

        audits = (
            audits
            .select_related(
                "application",
                "application__type",
                "auditor",
                "reviewer",
            )
            .order_by("-updated_at")
        )

        data = []

        for audit in audits:
            application = audit.application

            data.append(
                {
                    "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                    "status": audit.status,
                    "auditor_name": (
                        audit.auditor.username
                        if audit.auditor
                        else None
                    ),
                    "reviewer_name": (
                        audit.reviewer.username
                        if audit.reviewer
                        else None
                    ),
                    "application_name": application.name,
                    "application_id": application.id,
                    "application_type": (
                        application.type.name
                        if application.type
                        else None
                    ),
                    "assigned_for_review_at": format_datetime(
                        audit.updated_at
                    ),
                    "auditor": user_basic_data(audit.auditor),
                    "reviewer": user_basic_data(audit.reviewer),
                    "application": application_basic_data(
                        application
                    ),
                }
            )

        return Response(data, status=status.HTTP_200_OK)


# -----------------------------------------------------------------------------
# Assigned reviewer starts review
# -----------------------------------------------------------------------------

class StartReviewAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, audit_id):
        try:
            audit = AuditWorkflowService.start_review(
                audit_id=audit_id,
                actor=request.user,
            )
        except Audit.DoesNotExist:
            return Response(
                {"error": "Audit not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except AuditWorkflowError as exc:
            return workflow_error_response(exc)

        return Response(
            {
                "message": "Review is in progress.",
                "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                "audit_status": audit.status,
                "application_status": audit.application.status,
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------------------------
# Admin/reviewer sees ongoing reviews
# -----------------------------------------------------------------------------

class OngoingReviewAuditsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        role = get_role_name(user)
        
        if role == "admin":
            audits = Audit.objects.filter(
                status=Audit.Status.ONGOING_REVIEW
            )
        elif role == "auditor":
            audits = Audit.objects.filter(
                reviewer=user,
                status=Audit.Status.ONGOING_REVIEW,
            )
        else:
            return Response(
                {"error": "Invalid role."},
                status=status.HTTP_403_FORBIDDEN,
            )

        audits = (
            audits
            .select_related(
                "application",
                "application__type",
                "auditor",
                "reviewer",
            )
            .order_by("-updated_at")
        )

        data = []

        for audit in audits:
            data.append(
                {
                    "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                    "status": audit.status,
                    "auditor": user_basic_data(audit.auditor),
                    "reviewer": user_basic_data(audit.reviewer),
                    "application": application_basic_data(
                        audit.application
                    ),
                    "review_started_at": format_datetime(
                        audit.updated_at
                    ),
                }
            )

        return Response(data, status=status.HTTP_200_OK)


# -----------------------------------------------------------------------------
# Assigned reviewer completes review
# -----------------------------------------------------------------------------

class CompleteReviewAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, audit_id):
        remarks = request.data.get("remarks", "")

        try:
            audit = AuditWorkflowService.complete_review(
                audit_id=audit_id,
                actor=request.user,
                remarks=remarks,
            )
        except Audit.DoesNotExist:
            return Response(
                {"error": "Audit not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except AuditWorkflowError as exc:
            return workflow_error_response(exc)

        return Response(
            {
                "message": "Review completed successfully.",
                "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                "status": audit.status,
                "application_status": audit.application.status,
                "reviewed_at": format_datetime(audit.reviewed_at),
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------------------------
# Admin/reviewer sees completed reviews
# -----------------------------------------------------------------------------

class CompletedReviewAuditsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        role = get_role_name(user)

        if role == "admin":
            audits = Audit.objects.filter(
                status=Audit.Status.REVIEW_COMPLETED
            )
        elif role == "auditor":
            audits = Audit.objects.filter(
                reviewer=user,
                status=Audit.Status.REVIEW_COMPLETED,
            )
        else:
            return Response(
                {"error": "Invalid role."},
                status=status.HTTP_403_FORBIDDEN,
            )

        audits = (
            audits
            .select_related(
                "application",
                "application__type",
                "auditor",
                "reviewer",
            )
            .order_by("-reviewed_at", "-updated_at")
        )

        data = []

        for audit in audits:
            data.append(
                {
                    "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                    "status": audit.status,
                    "auditor": user_basic_data(audit.auditor),
                    "reviewer": user_basic_data(audit.reviewer),
                    "application": application_basic_data(
                        audit.application
                    ),
                    "audit_completed_at": format_datetime(
                        audit.audit_completed_at
                    ),
                    "reviewed_at": format_datetime(
                        audit.reviewed_at
                    ),
                    "remarks": audit.remarks,
                }
            )

        return Response(data, status=status.HTTP_200_OK)



# -----------------------------------------------------------------------------
# Accepted audit assignments
# -----------------------------------------------------------------------------

class AcceptedAuditAssignmentsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        role = get_role_name(user)

        if role == "admin":
            # Admin sees all accepted audit assignments
            audits = Audit.objects.filter(
                status=Audit.Status.ASSIGNED
            )

        elif role == "auditor":
            # Auditor sees only audits accepted by them
            audits = Audit.objects.filter(
                auditor=user,
                status=Audit.Status.ASSIGNED
            )

        else:
            return Response(
                {
                    "error": (
                        "Only administrators and auditors can "
                        "view accepted audit assignments."
                    ),
                    "code": "not_authorized",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        audits = (
            audits
            .select_related(
                "application",
                "application__type",
                "auditor",
                "assigned_by",
            )
            .order_by(
                "-assignment_responded_at",
                "-updated_at",
            )
        )

        serializer = AuditSerializer(
            audits,
            many=True,
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )
# -----------------------------------------------------------------------------
# Compare assigned DPACOMPASS audits with Consent Management
# -----------------------------------------------------------------------------

class AssignedConsentStatusAPIView(APIView):
    permission_classes = [IsAuthenticated]
    CONSENT_MANAGEMENT_URL = "http://127.0.0.1:8000"

    def get(self, request):
        user = request.user
        role = get_role_name(user)

        if role == "admin":
            audits = Audit.objects.filter(
                status=Audit.Status.ASSIGNED
            )

        elif role == "auditor":
            audits = Audit.objects.filter(
                auditor=user,
                status=Audit.Status.ASSIGNED,
            )

        else:
            audits = Audit.objects.filter(
                application__owner=user,
                status=Audit.Status.ASSIGNED,
            )

        audits = (
            audits
            .select_related(
                "application",
                "application__type",
                "auditor",
                "assigned_by",
            )
            .order_by("-created_at")
        )

        data = []

        for audit in audits:
            consent_exists = False
            consent_status = "PENDING"
            consent_steps = {}

            try:
                response = requests.get(
                    f"{self.CONSENT_MANAGEMENT_URL}/api/audits/"
                    f"{audit.public_audit_id}/status/",
                    timeout=5,
                )

                if response.status_code == 200:
                    result = response.json()

                    consent_exists = True
                    consent_status = result.get(
                        "status",
                        "UNKNOWN",
                    )
                    consent_steps = result.get(
                        "steps",
                        {},
                    )

                elif response.status_code == 404:
                    consent_exists = False
                    consent_status = "NOT_EXECUTED"

                else:
                    consent_status = "UNAVAILABLE"

            except requests.RequestException:
                consent_status = "UNAVAILABLE"

            data.append(
                {
                    "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                    "status": audit.status,
                    "application": application_basic_data(
                        audit.application
                    ),
                    "auditor": user_basic_data(
                        audit.auditor
                    ),
                    "consent_management": {
                        "exists": consent_exists,
                        "status": consent_status,
                        "steps": consent_steps,
                    },
                }
            )

        return Response(
            data,
            status=status.HTTP_200_OK,
        )




    # -------------------------------------------------------------------------
# DPACOMPASS started audits + Consent Management execution status
# -------------------------------------------------------------------------

class DPACOMPASSStartedAuditsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    CONSENT_MANAGEMENT_URL = "http://127.0.0.1:8000"

    def get(self, request):
        user = request.user
        role = get_role_name(user)

        # ---------------------------------------------------------
        # ROLE-BASED HIERARCHY
        # ---------------------------------------------------------
        # DPACOMPASS status is NOT used for filtering.
        # Consent Management is the source of truth for whether
        # the audit is RUNNING or COMPLETED.
        # ---------------------------------------------------------

        if role in ("superadmin", "admin"):

            audits = Audit.objects.all()

        elif role == "auditor":

            audits = Audit.objects.filter(
                auditor=user,
            )

        elif role == "user":

            audits = Audit.objects.filter(
                application__owner=user,
            )

        else:

            return Response(
                {
                    "success": False,
                    "error": "You are not authorized to view started audits.",
                    "code": "not_authorized",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # ---------------------------------------------------------
        # OPTIMIZE DATABASE QUERY
        # ---------------------------------------------------------

        audits = (
            audits
            .select_related(
                "application",
                "application__type",
                "auditor",
                "assigned_by",
            )
            .exclude(
                public_audit_id__isnull=True
            )
            .exclude(
                public_audit_id=""
            )
            .order_by(
                "-updated_at",
                "-created_at",
            )
        )

        data = []

        # ---------------------------------------------------------
        # CONSENT MANAGEMENT IS THE SOURCE OF TRUTH
        # ---------------------------------------------------------

        for audit in audits:

            try:

                response = requests.get(
                    f"{self.CONSENT_MANAGEMENT_URL}"
                    f"/api/audits/"
                    f"{audit.public_audit_id}/status/",
                    timeout=5,
                )

                # -------------------------------------------------
                # CONSENT MANAGEMENT AUDIT MUST EXIST
                # -------------------------------------------------

                if response.status_code != 200:
                    continue

                result = response.json()

                consent_status = result.get(
                    "status",
                    "UNKNOWN",
                )

                # -------------------------------------------------
                # ONLY RUNNING AND COMPLETED ARE SHOWN
                # -------------------------------------------------

                if consent_status not in (
                    "RUNNING",
                    "COMPLETED",
                ):
                    continue

                consent_steps = result.get(
                    "steps",
                    {},
                )

                # -------------------------------------------------
                # FINAL RESPONSE RECORD
                # -------------------------------------------------

                data.append(
                    {
                        "audit_id": audit.id,

                        "public_audit_id": audit.public_audit_id,

                        "dpacompass_status": audit.status,

                        "application": application_basic_data(
                            audit.application
                        ),

                        "auditor": user_basic_data(
                            audit.auditor
                        ),

                        "assigned_by": user_basic_data(
                            audit.assigned_by
                        ),

                        "started_at": format_datetime(
                            audit.updated_at
                        ),

                        "consent_management": {
                            "exists": True,
                            "status": consent_status,
                            "steps": consent_steps,
                        },
                    }
                )

            except requests.RequestException:
                # Consent Management unavailable.
                continue

        # ---------------------------------------------------------
        # FINAL RESPONSE
        # ---------------------------------------------------------

        return Response(
            {
                "success": True,
                "count": len(data),
                "role": role,
                "audits": data,
            },
            status=status.HTTP_200_OK,
        )




class ConsentAuditStartSyncAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        public_audit_id = request.data.get("public_audit_id")

        if not isinstance(public_audit_id, str) or not public_audit_id.strip():
            return Response(
                {
                    "success": False,
                    "error": "public_audit_id is required.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        public_audit_id = public_audit_id.strip()

        try:
            audit = Audit.objects.get(
                public_audit_id=public_audit_id
            )

        except Audit.DoesNotExist:
            return Response(
                {
                    "success": False,
                    "error": "Audit not found.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        audit.status = Audit.Status.IN_PROGRESS

        audit.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        return Response(
            {
                "success": True,
                "public_audit_id": audit.public_audit_id,
                "status": audit.status,
            },
            status=status.HTTP_200_OK,
        )




class ConsolidatedAuditResultAPIView(APIView):
    permission_classes = [AllowAny]

    CONSENT_MANAGEMENT_URL = "http://127.0.0.1:8000"

    def get(self, request, public_audit_id):

        # ---------------------------------------------------------
        # 1. Get DPACOMPASS audit
        # ---------------------------------------------------------
        audit = get_object_or_404(
            Audit,
            public_audit_id=public_audit_id,
        )

        # ---------------------------------------------------------
        # 2. Scanner results
        # ---------------------------------------------------------
        scan_jobs = (
            ScanJob.objects
            .filter(audit=audit)
            .select_related("scanner")
            .prefetch_related("findings")
            .order_by("created_at")
        )

        scanner_results = []

        severity_summary = {
            "INFO": 0,
            "LOW": 0,
            "MEDIUM": 0,
            "HIGH": 0,
            "CRITICAL": 0,
        }

        total_findings = 0

        for scan_job in scan_jobs:

            findings = []

            for finding in scan_job.findings.all():

                severity = finding.severity

                if severity in severity_summary:
                    severity_summary[severity] += 1

                total_findings += 1

                findings.append(
                    {
                        "id": finding.id,
                        "finding_type": finding.finding_type,
                        "severity": finding.severity,
                        "status": finding.status,
                        "dpdp_reference": finding.dpdp_reference,
                        "title": finding.title,
                        "description": finding.description,
                        "metadata": finding.metadata,
                        "evidence_file": (
                            request.build_absolute_uri(
                                finding.evidence_file.url
                            )
                            if finding.evidence_file
                            else None
                        ),
                        "created_at": finding.created_at,
                    }
                )

            scanner_results.append(
                {
                    "scan_job_id": scan_job.id,
                    "scanner": {
                        "id": scan_job.scanner.id,
                        "name": scan_job.scanner.name,
                        "scanner_key": scan_job.scanner.scanner_key,
                    },
                    "url": scan_job.url,
                    "status": scan_job.status,
                    "started_at": scan_job.started_at,
                    "completed_at": scan_job.completed_at,
                    "result": scan_job.result,
                    "error_message": scan_job.error_message,
                    "findings": findings,
                }
            )

        # ---------------------------------------------------------
        # 3. Consent Management results
        # ---------------------------------------------------------
        consent_management = {
            "success": False,
            "status": "NOT_EXECUTED",
            "audit": None,
            "steps": [],
        }

        try:

            response = requests.get(
                f"{self.CONSENT_MANAGEMENT_URL}"
                f"/api/audits/"
                f"{public_audit_id}/complete-result/",
                timeout=15,
            )

            if response.status_code == 200:
                consent_management = response.json()

        except requests.RequestException:
            pass

        # ---------------------------------------------------------
        # 4. Consent step summary
        # ---------------------------------------------------------
        consent_steps = consent_management.get(
            "steps",
            []
        )

        consent_summary = {
            "total": len(consent_steps),
            "completed": 0,
            "failed": 0,
            "review": 0,
            "other": 0,
        }

        for step in consent_steps:

            step_status = str(
                step.get("status", "")
            ).upper()

            if step_status == "COMPLETED":
                consent_summary["completed"] += 1

            elif step_status == "FAILED":
                consent_summary["failed"] += 1

            elif step_status in (
                "REVIEW",
                "REQUIRES_REVIEW",
            ):
                consent_summary["review"] += 1

            else:
                consent_summary["other"] += 1

        # ---------------------------------------------------------
        # 5. Overall status
        # ---------------------------------------------------------
        overall_status = "PASS"

        if (
            severity_summary["CRITICAL"] > 0
            or severity_summary["HIGH"] > 0
            or consent_summary["failed"] > 0
        ):
            overall_status = "FAIL"

        elif consent_summary["review"] > 0:
            overall_status = "REVIEW"

        # ---------------------------------------------------------
        # 6. Final consolidated result
        # ---------------------------------------------------------
        return Response(
            {
                "success": True,

                "audit": {
                    "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                    "status": audit.status,
                    "application": application_basic_data(
                        audit.application
                    ),
                    "auditor": user_basic_data(
                        audit.auditor
                    ),
                    "reviewer": user_basic_data(
                        audit.reviewer
                    ),
                    "created_at": audit.created_at,
                    "updated_at": audit.updated_at,
                    "audit_completed_at": (
                        audit.audit_completed_at
                    ),
                    "remarks": audit.remarks,
                },

                "summary": {
                    "overall_status": overall_status,

                    "scanner": {
                        "scan_jobs": len(scanner_results),
                        "total_findings": total_findings,
                        "severity": severity_summary,
                    },

                    "consent_management": consent_summary,
                },

                "scanner_results": scanner_results,

                "consent_management": consent_management,
            },
            status=status.HTTP_200_OK,
        )


class MarkAuditCompletedAPIView(APIView):
    permission_classes = [IsAuthenticated]

    # Prefer configuring this in settings.py.
    CONSENT_MANAGEMENT_URL = getattr(
        settings,
        "CONSENT_MANAGEMENT_URL",
        "http://127.0.0.1:8000",
    )

    def post(self, request, public_audit_id):
        user = request.user

        # --------------------------------------------------
        # 1. Check user role
        # --------------------------------------------------
        role_obj = getattr(user, "role", None)
        role = (
            getattr(role_obj, "name", "") or ""
        ).strip().lower()

        if role not in ("admin", "auditor"):
            return Response(
                {
                    "success": False,
                    "error": "Only admins and auditors can complete audits.",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # --------------------------------------------------
        # 2. Fetch audit and verify ownership
        # --------------------------------------------------
        audit = get_object_or_404(
            Audit.objects.select_related("auditor"),
            public_audit_id=public_audit_id,
        )

        if role == "auditor" and audit.auditor_id != user.id:
            return Response(
                {
                    "success": False,
                    "error": "You can complete only your own audits.",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # --------------------------------------------------
        # 3. Check scanner jobs
        # --------------------------------------------------
        scan_jobs = audit.scan_jobs.all()

        total_jobs = scan_jobs.count()

        if total_jobs == 0:
            return Response(
                {
                    "success": False,
                    "error": "No scanner jobs found for this audit.",
                    "audit_status": audit.status,
                },
                status=status.HTTP_409_CONFLICT,
            )

        incomplete_jobs = scan_jobs.exclude(
            status="COMPLETED"
        )

        if incomplete_jobs.exists():
            return Response(
                {
                    "success": False,
                    "error": "Some scanner jobs are not completed.",
                    "audit_status": audit.status,
                    "scanner_jobs": {
                        "total": total_jobs,
                        "completed": scan_jobs.filter(
                            status="COMPLETED"
                        ).count(),
                        "incomplete": incomplete_jobs.count(),
                        "details": [
                            {
                                "scan_job_id": job.id,
                                "status": job.status,
                            }
                            for job in incomplete_jobs
                        ],
                    },
                },
                status=status.HTTP_409_CONFLICT,
            )

        # --------------------------------------------------
        # 4. Check Consent Management status
        # --------------------------------------------------
        try:
            response = requests.get(
                (
                    f"{self.CONSENT_MANAGEMENT_URL.rstrip('/')}"
                    f"/api/audits/{public_audit_id}/status/"
                ),
                timeout=10,
            )

            if response.status_code != 200:
                return Response(
                    {
                        "success": False,
                        "error": (
                            "Could not verify Consent Management status."
                        ),
                        "consent_http_status": response.status_code,
                    },
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )

            consent_data = response.json()

        except (requests.RequestException, ValueError):
            return Response(
                {
                    "success": False,
                    "error": (
                        "Consent Management is unavailable or returned "
                        "an invalid response. Audit was not completed."
                    ),
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        consent_status = str(
            consent_data.get("status", "")
        ).strip().upper()

        if consent_status != "COMPLETED":
            return Response(
                {
                    "success": False,
                    "error": (
                        "Consent Management processing is not completed."
                    ),
                    "consent_status": consent_status or "UNKNOWN",
                    "audit_status": audit.status,
                },
                status=status.HTTP_409_CONFLICT,
            )

        # --------------------------------------------------
        # 5. Update audit only after all checks pass
        # --------------------------------------------------
        with transaction.atomic():
            audit = Audit.objects.select_for_update().get(
                pk=audit.pk
            )

            # Recheck ownership and status after acquiring the lock.
            if role == "auditor" and audit.auditor_id != user.id:
                return Response(
                    {
                        "success": False,
                        "error": "You are not the owner of this audit.",
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

            if audit.status == Audit.Status.AUDIT_COMPLETED:
                return Response(
                    {
                        "success": True,
                        "message": "Audit is already completed.",
                        "public_audit_id": audit.public_audit_id,
                        "status": audit.status,
                        "audit_completed_at": format_datetime(
                            audit.audit_completed_at
                        ),
                    },
                    status=status.HTTP_200_OK,
                )

            audit.status = Audit.Status.AUDIT_COMPLETED
            audit.audit_completed_at = timezone.now()

            audit.save(
                update_fields=[
                    "status",
                    "audit_completed_at",
                    "updated_at",
                ]
            )

        return Response(
            {
                "success": True,
                "message": "Audit completed successfully.",
                "audit_id": audit.id,
                "public_audit_id": audit.public_audit_id,
                "status": audit.status,
                "audit_completed_at": format_datetime(
                    audit.audit_completed_at
                ),
                "checks": {
                    "scanner_jobs": "COMPLETED",
                    "consent_management": "COMPLETED",
                },
            },
            status=status.HTTP_200_OK,
        )




class CompletedBothAuditsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from checklists.models import AuditReport

        role_obj = getattr(request.user, "role", None)
        role = (getattr(role_obj, "name", "") or "").strip().lower()

        if role not in ("admin", "auditor"):
            return Response(
                {"error": "Only admins and auditors can view completed audits."},
                status=status.HTTP_403_FORBIDDEN,
            )

        audits = Audit.objects.select_related(
            "application", "auditor"
        ).order_by("-updated_at")

        if role == "auditor":
            audits = audits.filter(auditor=request.user)

        completed_audits = []

        for audit in audits:
            # 1. Check Breach Management
            jobs = list(audit.scan_jobs.select_related("scanner").all())

            if not jobs or any(
                job.status != "COMPLETED" for job in jobs
            ):
                continue

            # 2. Check Consent Management
            try:
                response = requests.get(
                    (
                        f"{settings.CONSENT_MANAGEMENT_URL.rstrip('/')}"
                        f"/api/audits/{audit.public_audit_id}/status/"
                    ),
                    timeout=5,
                )

                if response.status_code != 200:
                    continue

                consent_status = str(
                    response.json().get("status", "")
                ).strip().upper()

            except (requests.RequestException, ValueError):
                continue

            if consent_status != "COMPLETED":
                continue

            # 3. Check whether the report has been generated and saved
            saved_report = AuditReport.objects.filter(
                audit=audit,
                status="REPORT_GENERATED",
            ).first()

            report_exists = bool(
                saved_report
                and saved_report.report_data is not None
                and saved_report.rendered_html
            )

            completed_audits.append({
                "audit_id": audit.id,
                "public_audit_id": audit.public_audit_id,
                "audit_status": audit.status,
                "application": getattr(
                    audit.application, "name", None
                ),
                "consent_management_status": "COMPLETED",
                "breach_management_status": "COMPLETED",

                # Both audit systems are completed
                "report_ready": True,

                # Report generation status
                "report_exists": report_exists,
                "report_status": (
                    "REPORT_GENERATED"
                    if report_exists
                    else "NOT_GENERATED"
                ),
                "report_generated_at": (
                    saved_report.generated_at.isoformat()
                    if report_exists and saved_report.generated_at
                    else None
                ),
            })

        return Response(
            {
                "count": len(completed_audits),
                "results": completed_audits,
            },
            status=status.HTTP_200_OK,
        )

from urllib.parse import quote

import requests

from django.conf import settings
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView


class AssignedToolExecutionStatusAPIView(APIView):
    """
    Returns assigned audits along with execution status from:
    1. Consent Management
    2. Breach Management

    Both services are queried using public_audit_id.

    If an audit does not exist in one service, that service returns
    NOT_EXECUTED without affecting the other service.
    """

    permission_classes = [IsAuthenticated]

    CONSENT_MANAGEMENT_URL = getattr(
        settings,
        "CONSENT_MANAGEMENT_URL",
        "http://127.0.0.1:8000",
    )

    BREACH_MANAGEMENT_URL = getattr(
        settings,
        "BREACH_MANAGEMENT_URL",
        "http://127.0.0.1:8002",
    )

    REQUEST_TIMEOUT = 5

    def fetch_tool_status(self, url):
        """
        Fetch execution status from an external tool service.
        """

        try:
            response = requests.get(
                url,
                timeout=self.REQUEST_TIMEOUT,
            )

            # Audit does not exist in this tool.
            if response.status_code == 404:
                return {
                    "exists": False,
                    "status": "NOT_EXECUTED",
                    "details": {},
                }

            # Service returned another unsuccessful HTTP status.
            if not response.ok:
                return {
                    "exists": False,
                    "status": "UNAVAILABLE",
                    "details": {
                        "http_status": response.status_code,
                    },
                }

            result = response.json()

            if not isinstance(result, dict):
                return {
                    "exists": False,
                    "status": "UNAVAILABLE",
                    "details": {
                        "error": "Invalid response format",
                    },
                }

            tool_status = str(
                result.get("status", "UNKNOWN")
            ).upper()

            return {
                "exists": True,
                "status": tool_status,
                "details": result,
            }

        except requests.Timeout:
            return {
                "exists": False,
                "status": "UNAVAILABLE",
                "details": {
                    "error": "Tool service request timed out",
                },
            }

        except requests.RequestException as exc:
            return {
                "exists": False,
                "status": "UNAVAILABLE",
                "details": {
                    "error": str(exc),
                },
            }

        except ValueError:
            return {
                "exists": False,
                "status": "UNAVAILABLE",
                "details": {
                    "error": "Invalid JSON response from tool service",
                },
            }

    def get(self, request):
        user = request.user
        role = get_role_name(user)

        # -----------------------------------------
        # Role-based audit visibility
        # -----------------------------------------

        if role == "admin":
            audits = Audit.objects.filter(
                status__in=[
            Audit.Status.ASSIGNED,
            Audit.Status.IN_PROGRESS,
            ]
            )

        elif role == "auditor":
            audits = Audit.objects.filter(
                auditor=user,
                status__in=[
                    Audit.Status.ASSIGNED,
                    Audit.Status.IN_PROGRESS,
                    ]
            )

        else:
            audits = Audit.objects.filter(
                application__owner=user,
                status__in=[
                Audit.Status.ASSIGNED,
                Audit.Status.IN_PROGRESS,
                ]
            )

        audits = (
            audits
            .select_related(
                "application",
                "application__type",
                "auditor",
                "assigned_by",
            )
            .exclude(public_audit_id__isnull=True)
            .exclude(public_audit_id="")
            .order_by("-created_at")
        )

        results = []

        # -----------------------------------------
        # Query both tool services for each audit
        # -----------------------------------------

        for audit in audits:
            public_audit_id = str(audit.public_audit_id)

            encoded_audit_id = quote(
                public_audit_id,
                safe="",
            )

            consent_url = (
                f"{self.CONSENT_MANAGEMENT_URL.rstrip('/')}"
                f"/api/audits/{encoded_audit_id}/status/"
            )

            breach_url = (
                f"{self.BREACH_MANAGEMENT_URL.rstrip('/')}"
                f"/api/scanner/audits/{encoded_audit_id}/status/"
            )

            # Each call is independent.
            consent = self.fetch_tool_status(consent_url)
            breach = self.fetch_tool_status(breach_url)

            consent_details = consent["details"]
            breach_details = breach["details"]

            results.append({
                "audit_id": audit.id,
                "public_audit_id": public_audit_id,
                "dpacompass_status": audit.status,

                "application": application_basic_data(
                    audit.application,
                ),

                "auditor": user_basic_data(
                    audit.auditor,
                ),

                "assigned_by": user_basic_data(
                    audit.assigned_by,
                ),

                "tools": {
                    "consent_management": {
                        "exists": consent["exists"],
                        "status": consent["status"],
                        "steps": consent_details.get(
                            "steps",
                            {},
                        ),
                        "crawl_progress": consent_details.get(
                            "crawl_progress",
                        ),
                        "error": consent_details.get(
                            "error",
                        ),
                    },

                    "breach_management": {
                        "exists": breach["exists"],
                        "status": breach["status"],
                        "progress": breach_details.get(
                            "progress",
                            0,
                        ),
                        "started_at": breach_details.get(
                            "started_at",
                        ),
                        "completed_at": breach_details.get(
                            "completed_at",
                        ),
                        "error_message": breach_details.get(
                            "error_message",
                        ),
                        "findings_count": breach_details.get(
                            "findings_count",
                        ),
                    },
                },
            })

        return Response(
            {
                "success": True,
                "count": len(results),
                "results": results,
            },
            status=status.HTTP_200_OK,
        )



class ReportGeneratedAuditListAPIView(APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request):

        user = request.user

        # ---------------------------------------------
        # 1. Base queryset: Report Generated Audits
        # ---------------------------------------------

        audits = (
            Audit.objects
            .select_related(
                "application",
                "application__type",
                "auditor",
                "reviewer",
            )
            .filter(
                status=Audit.Status.REPORT_GENERATED,
            )
            .order_by("-updated_at")
        )

        # ---------------------------------------------
        # 2. Role-based filtering
        # ---------------------------------------------

        role_name = (
            user.role.name.lower()
            if user.role
            else ""
        )

        if role_name == "admin":
            # Admin can view all report-generated audits
            pass

        elif role_name == "superadmin":
            # Super Admin can view all report-generated audits
            pass

        elif role_name == "auditor":
            # Auditor can view only audits assigned to them
            audits = audits.filter(
                auditor=user,
            )

        else:
            return Response(
                {
                    "success": False,
                    "message": "You do not have permission to view these reports.",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # ---------------------------------------------
        # 3. Fetch associated reports
        # ---------------------------------------------

        reports = AuditReport.objects.filter(
            audit__in=audits,
            status="REPORT_GENERATED",
        )

        report_map = {
            report.audit_id: report
            for report in reports
        }

        # ---------------------------------------------
        # 4. Build response
        # ---------------------------------------------

        results = []

        for audit in audits:

            report = report_map.get(audit.id)

            if not report:
                continue

            application = audit.application

            results.append(
                {
                    "audit_id": audit.id,

                    "public_audit_id": audit.public_audit_id,

                    "audit_status": audit.status,

                    "application": {
                        "id": application.id,
                        "name": application.name,
                        "department": application.department,
                        "url": application.url,
                        "status": application.status,
                        "type": (
                            application.type.name
                            if application.type
                            else None
                        ),
                    },

                    "auditor": {
                        "id": audit.auditor_id,
                        "username": audit.auditor.username,
                    },

                    "reviewer": (
                        {
                            "id": audit.reviewer_id,
                            "username": audit.reviewer.username,
                        }
                        if audit.reviewer
                        else None
                    ),

                    "report": {
                        "id": report.id,
                        "status": report.status,
                        "generated_at": report.generated_at,
                    },

                    "created_at": audit.created_at,
                    "updated_at": audit.updated_at,
                }
            )

        # ---------------------------------------------
        # 5. Return response
        # ---------------------------------------------

        return Response(
            {
                "success": True,
                "role": role_name,
                "total": len(results),
                "results": results,
            },
            status=status.HTTP_200_OK,
        )
class OwnerAssignedInProgressAuditsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        role_name = user.role.name.lower() if user.role else ""

        # RBAC: Only Application Owner roles can access this API
        if role_name not in ["auditee", "user"]:
            return Response(
                {"detail": "You do not have permission to view these audits."},
                status=status.HTTP_403_FORBIDDEN
            )

        # Data-level access control:
        # Return only audits for applications owned by the logged-in user
        audits = (
            Audit.objects.filter(
                application__owner_id=user.id,
                auditor__isnull=False,
            )
            .filter(
                Q(status__iexact="ASSIGNED")
                | Q(status__iexact="IN_PROGRESS")
            )
            .select_related("application", "auditor")
            .order_by("-id")
            .distinct()
        )

        data = []

        for audit in audits:
            data.append({
                "application_id": audit.application_id,
                "application_name": audit.application.name,
                "public_audit_id": audit.public_audit_id,
                "audit_status": audit.status,
                "auditor_id": audit.auditor_id,
                "auditor_name": (
                    f"{audit.auditor.first_name} "
                    f"{audit.auditor.last_name}"
                ).strip(),
            })

        return Response(
            {
                "success": True,
                "count": len(data),
                "data": data,
            },
            status=status.HTTP_200_OK
        )


import uuid
from datetime import datetime

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status


class GenerateSelfCheckIDAPIView(APIView):

    def post(self, request):
        year = datetime.now().year
        unique_id = uuid.uuid4().hex[:16].upper()

        public_audit_id = f"SELF-CHECK-{year}-{unique_id}"

        return Response({
            "success": True,
            "audit_type": "SELF_CHECK",
            "public_audit_id": public_audit_id
        }, status=status.HTTP_200_OK)