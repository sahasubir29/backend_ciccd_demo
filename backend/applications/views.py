from django.shortcuts import get_object_or_404

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db import transaction
from rest_framework.permissions import AllowAny
from audits.models import Audit
from .models import Application
from audits.models import Audit
from audits.models import Audit
from audits.services import (
    AuditWorkflowError,
    AuditWorkflowService,
)
from checklists.models import AuditReport
from users.models import User
from users.permissions import IsAdmin, IsAuditee

from .models import Application, ApplicationType
from .serializers import (
    ApplicationSerializer,
    ApplicationTypeSerializer,
)
class ApplicationTypeCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request):
        serializer = ApplicationTypeSerializer(data=request.data)

        if serializer.is_valid():
            serializer.save()

            return Response({
                "message": "Application type created successfully",
                "data": serializer.data
            }, status=status.HTTP_201_CREATED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
class ApplicationTypeListView(APIView):
    permission_classes = [IsAuthenticated]  # optional

    def get(self, request):
        types = ApplicationType.objects.all().order_by('name')
        serializer = ApplicationTypeSerializer(types, many=True)

        return Response({
            "status": "success",
            "count": len(serializer.data),
            "data": serializer.data
        })
    
class ApplicationCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ApplicationSerializer(data=request.data)

        serializer.is_valid(raise_exception=True)

        application = serializer.save(owner=request.user)

        return Response(
            {
                "status": "success",
                "message": "Application created successfully",
                "data": ApplicationSerializer(application).data,
            },
            status=status.HTTP_201_CREATED,
        )

class ApplicationListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        

        user = request.user

        # Admin can see all applications
        if user.role and user.role.name.lower() == "admin":
            applications = Application.objects.all().order_by("-created_at")
        else:
            applications = Application.objects.filter(
                owner=user
            ).order_by("-created_at")

        serializer = ApplicationSerializer(
            applications,
            many=True
        )

        application_data = serializer.data

        # Add published reports to each application
        for app_data in application_data:
            application_id = app_data["id"]

            reports = (
                AuditReport.objects
                .filter(
                    audit__application_id=application_id,
                    published=True,
                    status="REPORT_GENERATED",
                )
                .select_related("audit")
                .order_by("-generated_at")
            )

            app_data["published_reports"] = [
                {
                    "public_audit_id": report.audit.public_audit_id,
                    "report_status": report.status,
                    "published": report.published,
                    "generated_at": report.generated_at,
                }
                for report in reports
            ]

        return Response(
            application_data,
            status=status.HTTP_200_OK
        )
class ApplicationDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, application_id):

        user = request.user

        try:

            # Admin can view all applications
            if user.role and user.role.name.lower() == "admin":

                application = Application.objects.get(
                    id=application_id
                )

            # Auditor can view assigned applications
            elif user.role and user.role.name.lower() == "auditor":

                application = Application.objects.get(
                    audits__auditor=user,
                    id=application_id
                )

            # Auditee/User can view own applications
            else:

                application = Application.objects.get(
                    id=application_id,
                    owner=user
                )

        except Application.DoesNotExist:

            return Response(
                {
                    "message": "Application not found"
                },
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = ApplicationSerializer(application)

        return Response(
            {
                "data": serializer.data
            },
            status=status.HTTP_200_OK
        )
    
class PendingApplicationListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):

        user = request.user

        # Admin can see all pending applications
        if user.role and user.role.name.lower() == "admin":

            applications = Application.objects.filter(
                status='pending'
            ).order_by('-created_at')

        # Auditee/User can see only their pending applications
        else:

            applications = Application.objects.filter(
                owner=user,
                status='pending'
            ).order_by('-created_at')

        serializer = ApplicationSerializer(
            applications,
            many=True
        )
        print(Response)
        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )
    
class ApprovedApplicationListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):

        user = request.user

        # Admin can see all approved applications
        if user.role and user.role.name.lower() == "admin":

            applications = Application.objects.filter(
                status='approved'
            ).order_by('-created_at')

        # Auditee/User can see only their approved applications
        else:

            applications = Application.objects.filter(
                owner=user,
                status='approved'
            ).order_by('-created_at')

        serializer = ApplicationSerializer(
            applications,
            many=True
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )
    

class RejectedApplicationListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):

        user = request.user

        # Admin can see all rejected applications
        if user.role and user.role.name.lower() == "admin":

            applications = Application.objects.filter(
                status='rejected'
            ).order_by('-created_at')

        # Auditee/User can see only their rejected applications
        else:

            applications = Application.objects.filter(
                owner=user,
                status='rejected'
            ).order_by('-created_at')

        serializer = ApplicationSerializer(
            applications,
            many=True
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )


class ApplicationStatusUpdateAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def patch(self, request, pk):
        user = request.user

        if not user.role or user.role.name.lower() != "admin":
            return Response(
                {
                    "message": (
                        "Only admin can update application status"
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            application = (
                Application.objects
                .select_for_update()
                .get(id=pk)
            )

        except Application.DoesNotExist:
            return Response(
                {
                    "message": "Application not found"
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        audit_exists = (
            application.audits
            .exclude(status=Audit.Status.FAILED)
            .exists()
        )

        if audit_exists:
            return Response(
                {
                    "message": (
                        "Application status is controlled by the "
                        "audit workflow after an audit has been "
                        "assigned."
                    ),
                    "code": "status_controlled_by_audit_workflow",
                },
                status=status.HTTP_409_CONFLICT,
            )

        status_value = request.data.get("status")
        remarks = request.data.get("remarks", "")

        allowed_statuses = {
            Application.Status.APPROVED,
            Application.Status.REJECTED,
            Application.Status.PENDING,
        }

        if status_value not in allowed_statuses:
            return Response(
                {
                    "message": "Invalid status"
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if (
            status_value == Application.Status.REJECTED
            and not remarks.strip()
        ):
            return Response(
                {
                    "message": (
                        "Remarks are required for rejection"
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        application.status = status_value

        if status_value == Application.Status.REJECTED:
            application.remarks = remarks.strip()
        else:
            application.remarks = None

        application.save(
            update_fields=[
                "status",
                "remarks",
            ]
        )

        return Response(
            {
                "message": (
                    f"Application {status_value} successfully"
                ),
                "data": {
                    "id": application.id,
                    "status": application.status,
                    "remarks": application.remarks,
                },
            },
            status=status.HTTP_200_OK,
        )

class ApplicationUpdateAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):

        user = request.user

        try:
            application = Application.objects.get(
                id=pk,
                owner=user
            )

        except Application.DoesNotExist:
            return Response(
                {"message": "Application not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = ApplicationSerializer(
            application,
            data=request.data,
            partial=True
        )

        if serializer.is_valid():

            # If rejected app edited again,
            # send back for review
            if application.status == "rejected":
                serializer.save(status="pending")

            else:
                serializer.save()

            return Response(
                {
                    "message": "Application updated successfully",
                    "data": serializer.data
                },
                status=status.HTTP_200_OK
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

# to update the audit application status and assign auditor to it 
class ApplicationAssignUpdateView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, app_id):
        auditor_id = request.data.get("auditor_id")
        audit_deadline = request.data.get("audit_deadline")

        if not auditor_id:
            return Response(
                {
                    "error": "auditor_id is required.",
                    "code": "missing_auditor_id",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            audit = AuditWorkflowService.assign_audit(
                application_id=app_id,
                auditor_id=auditor_id,
                assigned_by=request.user,
                audit_deadline=audit_deadline,
            )

        except Application.DoesNotExist:
            return Response(
                {
                    "error": "Application not found.",
                    "code": "application_not_found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        except User.DoesNotExist:
            return Response(
                {
                    "error": "Auditor not found.",
                    "code": "auditor_not_found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        except AuditWorkflowError as exc:
            return Response(
                {
                    "error": exc.message,
                    "code": exc.code,
                },
                status=exc.status_code,
            )

        auditor_name = (
            f"{audit.auditor.first_name} "
            f"{audit.auditor.last_name}"
        ).strip()

        return Response(
            {
                "status": "success",
                "message": "Application assigned successfully.",
                "data": {
                    "application_id": audit.application_id,
                    "status": audit.application.status,
                    "auditor_id": audit.auditor_id,
                    "auditor_name": auditor_name,
                    "audit_id": audit.id,
                    "audit_deadline": (
                        audit.audit_deadline.isoformat()
                        if audit.audit_deadline
                        else None
                    ),
                },
            },
            status=status.HTTP_200_OK,
        )



class PublicAuditDetailsAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, public_audit_id):

        audit = (
            Audit.objects
            .select_related(
                "application",
                "application__type"
            )
            .filter(public_audit_id=public_audit_id)
            .first()
        )

        if not audit:
            return Response(
                {
                    "status": "error",
                    "message": "Public audit not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        # Fetch latest published report
        report = (
            AuditReport.objects
            .filter(
                audit=audit,
                published=True,
                status="REPORT_GENERATED"
            )
            .order_by("-generated_at")
            .first()
        )

        if not report:
            return Response(
                {
                    "status": "error",
                    "message": "Published audit report not available."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        application = audit.application

        return Response(
            {
                "status": "success",
                "data": {
                    "public_audit_id": audit.public_audit_id,

                    "application": {
                        "name": application.name,
                        "url": application.url,
                        "description": application.description,
                        "application_type": (
                            application.type.name
                            if application.type else None
                        ),
                        "environment": application.environment,
                        "department": application.department,
                        "version": application.version,
                        "data_categories": application.data_categories
                    },

                    "audit": {
                        "status": audit.status,
                        "audit_completed_at": audit.audit_completed_at,
                        "reviewed_at": audit.reviewed_at
                    },

                    "report": {
                        "status": report.status,
                        "published": report.published,
                        "generated_at": report.generated_at
                    }
                }
            },
            status=status.HTTP_200_OK
        )
