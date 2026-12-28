import csv
from django.db.models import Q, Prefetch
from django.db.models import IntegerField
from django.db.models.functions import Cast, Substr
from audits.models import Audit, AuditorSubCheckResponse
import io
from django.conf import settings
from rest_framework.decorators import api_view
from django.shortcuts import get_object_or_404, render
from rest_framework.permissions import AllowAny
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.shortcuts import render, get_object_or_404
from openpyxl import load_workbook
import requests
from audits.models import Audit
from applications.models import Application
from scanner.models import Scanner, ScanJob
from .services.ai_evaluator import evaluate_checklists
from rest_framework import status, serializers
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from checklists.tasks import run_ai_evaluation
from rest_framework.decorators import permission_classes
from rest_framework.decorators import parser_classes
from users.permissions import IsAdmin
from rest_framework.parsers import MultiPartParser, FormParser
import os
from .models import (
    ChecklistDomain,
    ChecklistItem,
    Evidence,
    ChecklistEvidence,
    ApplicationType,
    SourceModule,
    SubCheck,
)
from .services.rule_engine import evaluate_excel_checklist
from .serializers import (
    ChecklistDomainSerializer,
    ChecklistItemSerializer,
    ChecklistItemReadSerializer,
    EvidenceSerializer,
    ChecklistEvidenceSerializer,
    ChecklistRequestSerializer,
    SourceModuleSerializer,
    SubCheckSerializer,
)
from .models import AIEvaluationJob
from .models import AuditorChecklistResponse
from .serializers import AuditorChecklistResponseSerializer
from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
import requests

from audits.models import Audit
from checklists.models import (
    ChecklistItem,
    AutomatedChecklistResult,
)
import json
from django.core.serializers.json import DjangoJSONEncoder
#------------------------------------------DYNAMIC CHECKLIST---------------------------
class CreateChecklistRequestAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):

        user = request.user

        # 🔒 Only auditor allowed
        if not user.role or user.role.name.lower() != "auditor":
            return Response(
                {"error": "Only auditors can create checklist requests"},
                status=403
            )

        data = request.data.copy()
        data['requested_by'] = user.id

        serializer = ChecklistRequestSerializer(data=data)

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=201)

        return Response(serializer.errors, status=400)



class ChecklistDomainListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request):
        domains = ChecklistDomain.objects.all()
        serializer = ChecklistDomainSerializer(domains, many=True)

        return Response(
            {
                "status": "success",
                "count": domains.count(),
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = ChecklistDomainSerializer(data=request.data)

        if serializer.is_valid():
            serializer.save()

            return Response(
                {
                    "status": "success",
                    "message": "Checklist domain created successfully",
                    "data": serializer.data,
                },
                status=status.HTTP_201_CREATED,
            )

        return Response(
            {
                "status": "error",
                "errors": serializer.errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )


class ChecklistDomainDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_object(self, pk):
        return ChecklistDomain.objects.filter(id=pk).first()

    def get(self, request, pk):
        domain = self.get_object(pk)

        if not domain:
            return Response(
                {
                    "status": "error",
                    "message": "Checklist domain not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = ChecklistDomainSerializer(domain)

        return Response(
            {
                "status": "success",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def put(self, request, pk):
        domain = self.get_object(pk)

        if not domain:
            return Response(
                {
                    "status": "error",
                    "message": "Checklist domain not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = ChecklistDomainSerializer(
            domain,
            data=request.data,
            partial=True,
        )

        if serializer.is_valid():
            serializer.save()

            return Response(
                {
                    "status": "success",
                    "message": "Checklist domain updated successfully",
                    "data": serializer.data,
                },
                status=status.HTTP_200_OK,
            )

        return Response(
            {
                "status": "error",
                "errors": serializer.errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    def delete(self, request, pk):
        domain = self.get_object(pk)

        if not domain:
            return Response(
                {
                    "status": "error",
                    "message": "Checklist domain not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        domain.delete()

        return Response(
            {
                "status": "success",
                "message": "Checklist domain deleted successfully",
            },
            status=status.HTTP_200_OK,
        )
    

from django.db import transaction
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated


class ChecklistItemListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request):
        items = (
            ChecklistItem.objects
            .select_related("domain")
            .prefetch_related(
                "application_types",
                "sub_checks__source_module",
            )
            .order_by("id")
        )

        serializer = ChecklistItemReadSerializer(items, many=True)

        return Response(
            {
                "status": "success",
                "count": items.count(),
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        data = request.data.copy()
        sub_checks = data.pop("sub_checks", [])

        if not isinstance(sub_checks, list):
            return Response(
                {
                    "status": "error",
                    "message": "sub_checks must be a list of objects.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Validate the structure of each subcheck.
        if not all(isinstance(sub_check, dict) for sub_check in sub_checks):
            return Response(
                {
                    "status": "error",
                    "message": "Each sub_check must be an object.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ChecklistItemSerializer(data=data)

        if not serializer.is_valid():
            return Response(
                {
                    "status": "error",
                    "errors": serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with transaction.atomic():
                item = serializer.save()

                subcheck_data = [
                    {
                        **sub_check,
                        "checklist": item.id,
                    }
                    for sub_check in sub_checks
                ]

                subcheck_serializer = SubCheckSerializer(
                    data=subcheck_data,
                    many=True,
                )

                subcheck_serializer.is_valid(raise_exception=True)
                subcheck_serializer.save()

        except serializers.ValidationError as exc:
            return Response(
                {
                    "status": "error",
                    "errors": exc.detail,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        item = (
            ChecklistItem.objects
            .select_related("domain")
            .prefetch_related(
                "application_types",
                "sub_checks__source_module",
            )
            .get(id=item.id)
        )

        return Response(
            {
                "status": "success",
                "message": "Checklist item created successfully.",
                "data": ChecklistItemReadSerializer(item).data,
            },
            status=status.HTTP_201_CREATED,
        )


class ChecklistItemDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_object(self, pk):
        return ChecklistItem.objects.select_related(
            "domain"
        ).prefetch_related(
            "application_types",
            "evidence_mappings__evidence",
        ).filter(id=pk).first()

    def get(self, request, pk):
        item = self.get_object(pk)

        if not item:
            return Response(
                {
                    "status": "error",
                    "message": "Checklist item not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = ChecklistItemReadSerializer(item)

        return Response(
            {
                "status": "success",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def put(self, request, pk):
        item = self.get_object(pk)

        if not item:
            return Response(
                {
                    "status": "error",
                    "message": "Checklist item not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        print("REQUEST DATA:", request.data)
        print("ITEM STATUS:", item.status)

        if item.status != "draft":
            return Response(
                {
                    "status": "error",
                    "message": "Only draft checklist item can be updated",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = request.data.copy()

        data.pop("status", None)
        data.pop("published_at", None)

        evidence_mappings = data.pop("evidence_mappings", None)

        checklist_serializer = ChecklistItemSerializer(
            item,
            data=data,
            partial=True,
        )

        if not checklist_serializer.is_valid():
            print("CHECKLIST SERIALIZER ERRORS:", checklist_serializer.errors)

            return Response(
                {
                    "status": "error",
                    "errors": checklist_serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        normalized_mappings = None

        if evidence_mappings is not None:
            if not isinstance(evidence_mappings, list):
                return Response(
                    {
                        "status": "error",
                        "message": "evidence_mappings must be a list",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            normalized_mappings = []

            for index, mapping in enumerate(evidence_mappings, start=1):
                if isinstance(mapping, int):
                    normalized_mappings.append(
                        {
                            "checklist": item.id,
                            "evidence": mapping,
                            "severity": "medium",
                            "is_required": True,
                            "order": index,
                            "guidance": "",
                            "dpdp_reference": "",
                            "collection_type": "manual",
                            "field_type": "file_upload",
                        }
                    )

                elif isinstance(mapping, dict):
                    normalized_mappings.append(
                        {
                            "severity": "medium",
                            "is_required": True,
                            "order": index,
                            "guidance": "",
                            "dpdp_reference": "",
                            "collection_type": "manual",
                            "field_type": "file_upload",
                            **mapping,
                            "checklist": item.id,
                        }
                    )

                else:
                    return Response(
                        {
                            "status": "error",
                            "message": "Each evidence mapping must be an ID or object",
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        try:
            with transaction.atomic():
                checklist_item = checklist_serializer.save()

                if normalized_mappings is not None:
                    checklist_item.evidence_mappings.all().delete()

                    mapping_serializer = ChecklistEvidenceSerializer(
                        data=normalized_mappings,
                        many=True,
                    )

                    if not mapping_serializer.is_valid():
                        print("MAPPING SERIALIZER ERRORS:", mapping_serializer.errors)

                        raise serializers.ValidationError(
                            {
                                "evidence_mappings": mapping_serializer.errors
                            }
                        )

                    for mapping_data in mapping_serializer.validated_data:
                        ChecklistEvidence.objects.create(
                            **mapping_data,
                        )

        except serializers.ValidationError as exc:
            return Response(
                {
                    "status": "error",
                    "errors": exc.detail,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        checklist_item = self.get_object(pk)
        read_serializer = ChecklistItemReadSerializer(checklist_item)

        return Response(
            {
                "status": "success",
                "message": "Checklist item updated successfully",
                "data": read_serializer.data,
            },
            status=status.HTTP_200_OK,
        )
    def delete(self, request, pk):
        item = self.get_object(pk)

        if not item:
            return Response(
                {
                    "status": "error",
                    "message": "Checklist item not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        if item.status != "draft":
            return Response(
                {
                    "status": "error",
                    "message": "Only draft checklist item can be deleted",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        item.delete()

        return Response(
            {
                "status": "success",
                "message": "Checklist item deleted successfully",
            },
            status=status.HTTP_200_OK,
        )
    

class PublishChecklistItemView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        item = ChecklistItem.objects.filter(id=pk).first()

        if not item:
            return Response(
                {
                    "status": "error",
                    "message": "Checklist item not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        if item.status != "draft":
            return Response(
                {
                    "status": "error",
                    "message": "Only draft checklist item can be published",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not item.application_types.exists():
            return Response(
                {
                    "status": "error",
                    "message": "Checklist item must have at least one application type",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        item.status = "published"
        item.published_at = timezone.now()
        item.save()

        return Response(
            {
                "status": "success",
                "message": "Checklist item published successfully",
            },
            status=status.HTTP_200_OK,
        )


class DeprecateChecklistItemView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        item = ChecklistItem.objects.filter(id=pk).first()

        if not item:
            return Response(
                {
                    "status": "error",
                    "message": "Checklist item not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        if item.status != "published":
            return Response(
                {
                    "status": "error",
                    "message": "Only published checklist item can be deprecated",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        item.status = "deprecated"
        item.save()

        return Response(
            {
                "status": "success",
                "message": "Checklist item deprecated successfully",
            },
            status=status.HTTP_200_OK,
        )
    
class EvidenceListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request):
        evidences = Evidence.objects.select_related(
            "scanner"
        ).all().order_by("id")

        serializer = EvidenceSerializer(
            evidences,
            many=True
        )

        return Response(
            {
                "status": "success",
                "count": evidences.count(),
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = EvidenceSerializer(
            data=request.data
        )

        if serializer.is_valid():
            evidence = serializer.save()

            return Response(
                {
                    "status": "success",
                    "message": "Evidence created successfully",
                    "data": EvidenceSerializer(evidence).data,
                },
                status=status.HTTP_201_CREATED,
            )

        return Response(
            {
                "status": "error",
                "errors": serializer.errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )


class EvidenceDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_object(self, pk):
        return Evidence.objects.filter(id=pk).first()

    def get(self, request, pk):
        evidence = self.get_object(pk)

        if not evidence:
            return Response(
                {
                    "status": "error",
                    "message": "Evidence not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = EvidenceSerializer(evidence)

        return Response(
            {
                "status": "success",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def put(self, request, pk):
        evidence = self.get_object(pk)

        if not evidence:
            return Response(
                {
                    "status": "error",
                    "message": "Evidence not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = EvidenceSerializer(
            evidence,
            data=request.data,
            partial=True,
        )

        if serializer.is_valid():
            serializer.save()

            return Response(
                {
                    "status": "success",
                    "message": "Evidence updated successfully",
                    "data": serializer.data,
                },
                status=status.HTTP_200_OK,
            )

        return Response(
            {
                "status": "error",
                "errors": serializer.errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    def delete(self, request, pk):
        evidence = self.get_object(pk)

        if not evidence:
            return Response(
                {
                    "status": "error",
                    "message": "Evidence not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        evidence.delete()

        return Response(
            {
                "status": "success",
                "message": "Evidence deleted successfully",
            },
            status=status.HTTP_200_OK,
        )
    
class ChecklistEvidenceListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request):
        mappings = ChecklistEvidence.objects.select_related(
            "checklist",
            "evidence"
        ).all()

        serializer = ChecklistEvidenceSerializer(
            mappings,
            many=True
        )

        return Response(
            {
                "status": "success",
                "count": mappings.count(),
                "data": serializer.data
            }
        )

    def post(self, request):
        checklist = ChecklistItem.objects.filter(
            id=request.data.get("checklist")
        ).first()

        if not checklist:
            return Response(
                {
                    "status": "error",
                    "message": "Checklist item not found"
                },
                status=status.HTTP_404_NOT_FOUND
            )

        if checklist.status != "draft":
            return Response(
                {
                    "status": "error",
                    "message": "Only draft checklist items can accept mappings"
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        serializer = ChecklistEvidenceSerializer(
            data=request.data
        )

        if serializer.is_valid():
            serializer.save()

            return Response(
                {
                    "status": "success",
                    "message": "Evidence mapped successfully",
                    "data": serializer.data
                },
                status=status.HTTP_201_CREATED
            )

        return Response(
            {
                "status": "error",
                "errors": serializer.errors
            },
            status=status.HTTP_400_BAD_REQUEST
        )
    
class ChecklistEvidenceDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_object(self, pk):
        return ChecklistEvidence.objects.filter(
            id=pk
        ).first()

    def get(self, request, pk):
        mapping = self.get_object(pk)

        if not mapping:
            return Response(
                {
                    "status": "error",
                    "message": "Mapping not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = ChecklistEvidenceSerializer(mapping)

        return Response(
            {
                "status": "success",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def put(self, request, pk):
        mapping = self.get_object(pk)

        if not mapping:
            return Response(
                {
                    "status": "error",
                    "message": "Mapping not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        if mapping.checklist.status != "draft":
            return Response(
                {
                    "status": "error",
                    "message": "Only draft checklist items can update mappings",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ChecklistEvidenceSerializer(
            mapping,
            data=request.data,
            partial=True,
        )

        if serializer.is_valid():
            serializer.save()

            return Response(
                {
                    "status": "success",
                    "message": "Mapping updated successfully",
                    "data": serializer.data,
                },
                status=status.HTTP_200_OK,
            )

        return Response(
            {
                "status": "error",
                "errors": serializer.errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    def delete(self, request, pk):
        mapping = self.get_object(pk)

        if not mapping:
            return Response(
                {
                    "status": "error",
                    "message": "Mapping not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        if mapping.checklist.status != "draft":
            return Response(
                {
                    "status": "error",
                    "message": "Only draft checklist items can delete mappings",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        mapping.delete()

        return Response(
            {
                "status": "success",
                "message": "Mapping deleted successfully",
            },
            status=status.HTTP_200_OK,
        )
    

class ApplicationChecklistView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, application_id):
        user = request.user
        role = user.role.name.lower() if user.role else None

        application = Application.objects.select_related(
            "type",
            "owner"
        ).filter(id=application_id).first()

        if not application:
            return Response(
                {
                    "status": "error",
                    "message": "Application not found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        if role == "admin":
            pass

        elif role == "auditor":
            # Allow access if the user is the original auditor OR the reviewer.
            # Also allow fallback when Application.auditor is set directly.
            assigned_audit = Audit.objects.filter(
                application_id=application.id
            ).filter(
                Q(auditor_id=user.id) | Q(reviewer_id=user.id)
            ).first()

            application_auditor_id = getattr(application, "auditor_id", None)
            is_application_auditor = application_auditor_id == user.id

            if not assigned_audit and not is_application_auditor:
                audit_exists = Audit.objects.filter(
                    application_id=application.id
                ).exists()

                if not audit_exists:
                    message = "Audit has not started for this application"
                else:
                    message = "Application is not assigned to this auditor or reviewer"

                return Response(
                    {
                        "status": "error",
                        "message": message,
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

        elif role == "auditee":
            if application.owner_id != user.id:
                return Response(
                    {
                        "status": "error",
                        "message": "Application not owned by this user",
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

        else:
            return Response(
                {
                    "status": "error",
                    "message": "Invalid role",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        if not application.type:
            return Response(
                {
                    "status": "error",
                    "message": "Application type not assigned",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        checklists = ChecklistItem.objects.filter(
            application_types=application.type,
            status="published",
        ).select_related(
            "domain"
        ).prefetch_related(
            "evidence_mappings__evidence__scanner"
        ).distinct().order_by(
            "domain__name",
            "clause"
        )

        domain_map = {}

        for checklist in checklists:
            domain = checklist.domain

            if not domain:
                continue

            if domain.id not in domain_map:
                domain_map[domain.id] = {
                    "domain_id": domain.id,
                    "domain_name": domain.name,
                    "domain_description": domain.description,
                    "total_checklists": 0,
                    "checklists": [],
                }

            evidence_data = []

            for mapping in checklist.evidence_mappings.all():
                evidence = mapping.evidence

                if not evidence:
                    continue

                evidence_data.append(
                    {
                        "mapping_id": mapping.id,
                        "evidence_id": evidence.id,
                        "name": evidence.name,
                        "description": evidence.description,
                        "collection_type": evidence.collection_type,
                        "data_provider": evidence.data_provider,
                        "field_type": evidence.field_type,
                        "is_required": mapping.is_required,
                        "severity": mapping.severity,
                        "order": mapping.order,
                        "guidance": mapping.guidance,
                        "dpdp_reference": mapping.dpdp_reference,
                        "scanner": (
                            {
                                "scanner_id": evidence.scanner.id,
                                "scanner_name": evidence.scanner.name,
                                "scanner_key": evidence.scanner.scanner_key,
                            }
                            if evidence.scanner
                            else None
                        ),
                    }
                )

            domain_map[domain.id]["checklists"].append(
                {
                    "id": checklist.id,
                    "clause": checklist.clause,
                    "description": checklist.description,
                    "version": checklist.version,
                    "status": checklist.status,
                    "published_at": checklist.published_at,
                    "evidence_count": len(evidence_data),
                    "evidence": evidence_data,
                }
            )

            domain_map[domain.id]["total_checklists"] += 1

        domains = list(domain_map.values())

        return Response(
            {
                "status": "success",
                "application": {
                    "id": application.id,
                    "name": application.name,
                    "type_id": application.type.id,
                    "type_name": application.type.name,
                    "status": application.status,
                },
                "total_domains": len(domains),
                "total_checklists": checklists.count(),
                "domains": domains,
            },
            status=status.HTTP_200_OK,
        )
    
class EvidenceScannerMapView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        evidence_id = request.data.get("evidence_id")
        scanner_key = request.data.get("scanner_key")

        name = request.data.get("name")
        description = request.data.get("description", "")

        if not scanner_key:
            return Response(
                {
                    "status": "error",
                    "message": "scanner_key is required"
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            scanner = Scanner.objects.get(
                scanner_key=scanner_key,
                is_active=True
            )

        except Scanner.DoesNotExist:
            return Response(
                {
                    "status": "error",
                    "message": "Scanner not found or inactive"
                },
                status=status.HTTP_404_NOT_FOUND
            )

        # =====================================
        # CASE 1: MAP EXISTING EVIDENCE
        # =====================================

        if evidence_id:
            try:
                evidence = Evidence.objects.get(
                    id=evidence_id,
                    is_active=True
                )

            except Evidence.DoesNotExist:
                return Response(
                    {
                        "status": "error",
                        "message": "Evidence not found"
                    },
                    status=status.HTTP_404_NOT_FOUND
                )

            if evidence.collection_type != "automated":
                return Response(
                    {
                        "status": "error",
                        "message": "Only automated evidence can be mapped with scanner"
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            evidence.scanner = scanner
            evidence.field_type = "scanner_result"
            evidence.data_provider = "system"
            evidence.save(
                update_fields=[
                    "scanner",
                    "field_type",
                    "data_provider",
                    "updated_at"
                ]
            )

            return Response(
                {
                    "status": "success",
                    "message": "Evidence mapped with scanner successfully",
                    "data": {
                        "evidence_id": evidence.id,
                        "evidence_name": evidence.name,
                        "collection_type": evidence.collection_type,
                        "field_type": evidence.field_type,
                        "data_provider": evidence.data_provider,
                        "scanner": {
                            "id": scanner.id,
                            "name": scanner.name,
                            "scanner_key": scanner.scanner_key
                        }
                    }
                },
                status=status.HTTP_200_OK
            )

        # =====================================
        # CASE 2: CREATE AUTOMATED EVIDENCE
        # =====================================

        if not name:
            return Response(
                {
                    "status": "error",
                    "message": "name is required when creating new evidence"
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        evidence = Evidence.objects.create(
            name=name,
            description=description,
            collection_type="automated",
            data_provider="system",
            field_type="scanner_result",
            scanner=scanner,
            is_active=True
        )

        return Response(
            {
                "status": "success",
                "message": "Automated evidence created and mapped with scanner successfully",
                "data": {
                    "evidence_id": evidence.id,
                    "evidence_name": evidence.name,
                    "collection_type": evidence.collection_type,
                    "field_type": evidence.field_type,
                    "data_provider": evidence.data_provider,
                    "scanner": {
                        "id": scanner.id,
                        "name": scanner.name,
                        "scanner_key": scanner.scanner_key
                    }
                }
            },
            status=status.HTTP_201_CREATED
        )
    
class EvidenceWithScannerView(APIView):
    #permission_classes = [IsAuthenticated]

    def get(self, request):

        evidence_items = Evidence.objects.filter(
            scanner__isnull=False,
            is_active=True
        ).select_related("scanner").order_by("name")

        data = []

        for evidence in evidence_items:
            data.append(
                {
                    #"evidence_id": evidence.id,
                    "evidence_name": evidence.name,
                    #"scanner_id": evidence.scanner.id,
                    "scanner_name": evidence.scanner.name,
                    #"scanner_key": evidence.scanner.scanner_key
                }
            )

        return Response(
            {
                "status": "success",
                "count": len(data),
                "data": data
            },
            status=status.HTTP_200_OK
        )







class ChecklistBulkUploadView(APIView):

    permission_classes = [AllowAny]

    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

    REQUIRED_COLUMNS = [
        "domain",
        "clause",
        "description",
    ]

    ALLOWED_COLUMNS = [
        "domain",
        "domain_description",
        "clause",
        "description",
        "version",
        "status",
        "application_types",
        "evidence_name",
        "evidence_description",
        "collection_type",
        "data_provider",
        "field_type",
        "scanner_key",
        "severity",
        "is_required",
        "order",
        "guidance",
        "dpdp_reference",
    ]

    VALID_STATUS = {
        "draft",
        "published",
        "deprecated",
    }

    VALID_COLLECTION_TYPES = {
        "manual",
        "automated",
        "hybrid",
    }

    VALID_DATA_PROVIDERS = {
        "auditor",
        "auditee",
        "system",
    }

    VALID_FIELD_TYPES = {
        "text",
        "textarea",
        "select",
        "checkbox",
        "date",
        "number",
        "file",
        "scanner_result",
        "boolean",
    }

    VALID_SEVERITIES = {
        "low",
        "medium",
        "high",
        "critical",
    }

    # =========================================================
    # HELPERS
    # =========================================================

    @staticmethod
    def _string(value):

        if value is None:
            return ""

        return str(value).strip()

    @staticmethod
    def _bool(value, default=False):

        if value is None:
            return default

        if isinstance(value, bool):
            return value

        value = str(value).strip().lower()

        if value in {"true", "1", "yes", "y"}:
            return True

        if value in {"false", "0", "no", "n"}:
            return False

        return default

    @staticmethod
    def _int(value, default=0):

        if value is None or str(value).strip() == "":
            return default

        try:
            return int(float(value))

        except (ValueError, TypeError):
            return default

    @staticmethod
    def _split_values(value):

        if value is None:
            return []

        value = str(value).strip()

        if not value:
            return []

        value = value.replace(";", ",")

        return [
            item.strip()
            for item in value.split(",")
            if item.strip()
        ]

    @staticmethod
    def _error(errors, row_number, field, message):

        errors.append({
            "row": row_number,
            "field": field,
            "error": message,
        })

    # =========================================================
    # CSV READER
    # =========================================================

    def _read_csv(self, uploaded_file):

        content = uploaded_file.read()

        try:
            decoded = content.decode("utf-8-sig")

        except UnicodeDecodeError:
            decoded = content.decode("utf-8")

        reader = csv.DictReader(
            io.StringIO(decoded)
        )

        if not reader.fieldnames:
            return [], []

        headers = [
            str(header).strip().lower()
            if header is not None
            else ""
            for header in reader.fieldnames
        ]

        rows = []

        for row in reader:

            normalized_row = {}

            for key, value in row.items():

                if key is None:
                    continue

                normalized_key = (
                    str(key).strip().lower()
                )

                normalized_row[normalized_key] = value

            rows.append(normalized_row)

        return headers, rows

    # =========================================================
    # XLSX READER
    # =========================================================

    def _read_xlsx(self, uploaded_file):

        workbook = load_workbook(
            uploaded_file,
            read_only=True,
            data_only=True,
        )

        worksheet = workbook.active

        rows_iterator = worksheet.iter_rows(
            values_only=True
        )

        try:
            header_row = next(rows_iterator)

        except StopIteration:
            return [], []

        headers = []

        for header in header_row:

            if header is None:
                headers.append("")

            else:
                headers.append(
                    str(header).strip().lower()
                )

        rows = []

        for values in rows_iterator:

            row = {}

            for index, header in enumerate(headers):

                if not header:
                    continue

                value = (
                    values[index]
                    if index < len(values)
                    else None
                )

                row[header] = value

            if any(
                value is not None
                and str(value).strip() != ""
                for value in row.values()
            ):
                rows.append(row)

        workbook.close()

        return headers, rows

    # =========================================================
    # POST
    # =========================================================

    def post(self, request):

        uploaded_file = request.FILES.get("file")

        # -----------------------------------------------------
        # FILE VALIDATION
        # -----------------------------------------------------

        if not uploaded_file:

            return Response(
                {
                    "success": False,
                    "message": (
                        "Please upload a file using "
                        "the 'file' field."
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if uploaded_file.size > self.MAX_FILE_SIZE:

            return Response(
                {
                    "success": False,
                    "message": (
                        "File size must not exceed 10 MB."
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        filename = uploaded_file.name.lower()

        # -----------------------------------------------------
        # READ FILE
        # -----------------------------------------------------

        if filename.endswith(".csv"):

            try:
                headers, rows = self._read_csv(
                    uploaded_file
                )

            except Exception as exc:

                return Response(
                    {
                        "success": False,
                        "message": (
                            f"Unable to read CSV file: "
                            f"{str(exc)}"
                        ),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        elif filename.endswith(".xlsx"):

            try:
                headers, rows = self._read_xlsx(
                    uploaded_file
                )

            except Exception as exc:

                return Response(
                    {
                        "success": False,
                        "message": (
                            f"Unable to read XLSX file: "
                            f"{str(exc)}"
                        ),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        else:

            return Response(
                {
                    "success": False,
                    "message": (
                        "Only .csv and .xlsx files "
                        "are supported."
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # -----------------------------------------------------
        # HEADER VALIDATION
        # -----------------------------------------------------

        errors = []

        headers = [
            str(header).strip().lower()
            for header in headers
            if header
        ]

        missing_columns = [
            column
            for column in self.REQUIRED_COLUMNS
            if column not in headers
        ]

        if missing_columns:

            return Response(
                {
                    "success": False,
                    "message": (
                        "Required columns are missing."
                    ),
                    "missing_columns": missing_columns,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        unsupported_columns = [
            column
            for column in headers
            if column not in self.ALLOWED_COLUMNS
        ]

        if unsupported_columns:

            return Response(
                {
                    "success": False,
                    "message": (
                        "Unsupported columns found."
                    ),
                    "unsupported_columns": (
                        unsupported_columns
                    ),
                    "allowed_columns": (
                        self.ALLOWED_COLUMNS
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not rows:

            return Response(
                {
                    "success": False,
                    "message": (
                        "The uploaded file contains "
                        "no records."
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # -----------------------------------------------------
        # LOAD MASTER DATA
        # -----------------------------------------------------

        application_types = {
            str(obj.name).strip().lower(): obj
            for obj in ApplicationType.objects.all()
        }

        scanners = {
            str(obj.scanner_key).strip().lower(): obj
            for obj in Scanner.objects.filter(
                is_active=True
            )
        }

        existing_domains = {
            str(obj.name).strip().lower(): obj
            for obj in ChecklistDomain.objects.all()
        }

        # -----------------------------------------------------
        # VALIDATION
        # -----------------------------------------------------

        validated_rows = []

        for row_index, row in enumerate(
            rows,
            start=2
        ):

            # -------------------------------------------------
            # BASIC FIELDS
            # -------------------------------------------------

            domain_name = self._string(
                row.get("domain")
            )

            # NEW:
            # Explicit domain_description is supported.
            #
            # If not present, the existing description column
            # will be used as domain description.
            #
            domain_description = self._string(
                row.get("domain_description")
            )

            clause = self._string(
                row.get("clause")
            )

            description = self._string(
                row.get("description")
            )

            # -------------------------------------------------
            # DOMAIN DESCRIPTION FALLBACK
            # -------------------------------------------------

            if not domain_description:
                domain_description = description

            version = (
                self._string(
                    row.get("version")
                )
                or "1.0"
            )

            status_value = (
                self._string(
                    row.get("status")
                ).lower()
                or "draft"
            )

            application_type_names = (
                self._split_values(
                    row.get("application_types")
                )
            )

            evidence_name = self._string(
                row.get("evidence_name")
            )

            evidence_description = self._string(
                row.get("evidence_description")
            )

            collection_type = (
                self._string(
                    row.get("collection_type")
                ).lower()
                or "manual"
            )

            data_provider = (
                self._string(
                    row.get("data_provider")
                ).lower()
                or "auditor"
            )

            field_type = (
                self._string(
                    row.get("field_type")
                ).lower()
                or "text"
            )

            # -------------------------------------------------
            # NORMALIZE FIELD TYPE
            # -------------------------------------------------

            field_type = field_type.replace(
                "-",
                "_"
            )

            if field_type in {
                "text area",
                "text_area",
                "textarea ",
            }:
                field_type = "textarea"

            scanner_key = self._string(
                row.get("scanner_key")
            )

            severity = (
                self._string(
                    row.get("severity")
                ).lower()
                or "medium"
            )

            is_required = self._bool(
                row.get("is_required"),
                default=False,
            )

            order_value = self._int(
                row.get("order"),
                default=0,
            )

            guidance = self._string(
                row.get("guidance")
            )

            dpdp_reference = self._string(
                row.get("dpdp_reference")
            )

            # -------------------------------------------------
            # REQUIRED FIELDS
            # -------------------------------------------------

            if not domain_name:

                self._error(
                    errors,
                    row_index,
                    "domain",
                    "Domain is required.",
                )

            if not clause:

                self._error(
                    errors,
                    row_index,
                    "clause",
                    "Clause is required.",
                )

            if not description:

                self._error(
                    errors,
                    row_index,
                    "description",
                    "Description is required.",
                )

            # -------------------------------------------------
            # STATUS
            # -------------------------------------------------

            if status_value not in self.VALID_STATUS:

                self._error(
                    errors,
                    row_index,
                    "status",
                    (
                        f"Invalid status "
                        f"'{status_value}'. "
                        f"Allowed values: "
                        f"{', '.join(sorted(self.VALID_STATUS))}."
                    ),
                )

            # -------------------------------------------------
            # APPLICATION TYPES
            # -------------------------------------------------

            resolved_application_types = []

            for application_type_name in (
                application_type_names
            ):

                application_type = (
                    application_types.get(
                        application_type_name.lower()
                    )
                )

                if not application_type:

                    self._error(
                        errors,
                        row_index,
                        "application_types",
                        (
                            f"Application type "
                            f"'{application_type_name}' "
                            f"does not exist."
                        ),
                    )

                else:

                    resolved_application_types.append(
                        application_type
                    )

            # -------------------------------------------------
            # COLLECTION TYPE
            # -------------------------------------------------

            if (
                collection_type
                not in self.VALID_COLLECTION_TYPES
            ):

                self._error(
                    errors,
                    row_index,
                    "collection_type",
                    (
                        f"Invalid collection_type "
                        f"'{collection_type}'. "
                        f"Allowed values: "
                        f"{', '.join(sorted(self.VALID_COLLECTION_TYPES))}."
                    ),
                )

            # -------------------------------------------------
            # DATA PROVIDER
            # -------------------------------------------------

            if (
                data_provider
                not in self.VALID_DATA_PROVIDERS
            ):

                self._error(
                    errors,
                    row_index,
                    "data_provider",
                    (
                        f"Invalid data_provider "
                        f"'{data_provider}'. "
                        f"Allowed values: "
                        f"{', '.join(sorted(self.VALID_DATA_PROVIDERS))}."
                    ),
                )

            # -------------------------------------------------
            # FIELD TYPE
            # -------------------------------------------------

            if field_type not in self.VALID_FIELD_TYPES:

                self._error(
                    errors,
                    row_index,
                    "field_type",
                    (
                        f"Invalid field_type "
                        f"'{field_type}'. "
                        f"Allowed values: "
                        f"{', '.join(sorted(self.VALID_FIELD_TYPES))}."
                    ),
                )

            # -------------------------------------------------
            # SEVERITY
            # -------------------------------------------------

            if severity not in self.VALID_SEVERITIES:

                self._error(
                    errors,
                    row_index,
                    "severity",
                    (
                        f"Invalid severity "
                        f"'{severity}'. "
                        f"Allowed values: "
                        f"{', '.join(sorted(self.VALID_SEVERITIES))}."
                    ),
                )

            # -------------------------------------------------
            # EVIDENCE
            # -------------------------------------------------

            has_evidence = bool(
                evidence_name
            )

            scanner = None

            if has_evidence:

                # ---------------------------------------------
                # AUTOMATED / HYBRID
                # ---------------------------------------------

                if collection_type in {
                    "automated",
                    "hybrid",
                }:

                    if field_type != "scanner_result":

                        self._error(
                            errors,
                            row_index,
                            "field_type",
                            (
                                "Automated or hybrid "
                                "evidence must use "
                                "field_type "
                                "'scanner_result'."
                            ),
                        )

                    if not scanner_key:

                        self._error(
                            errors,
                            row_index,
                            "scanner_key",
                            (
                                "scanner_key is required "
                                "for automated or "
                                "hybrid evidence."
                            ),
                        )

                # ---------------------------------------------
                # SCANNER RESULT
                # ---------------------------------------------

                if field_type == "scanner_result":

                    if collection_type not in {
                        "automated",
                        "hybrid",
                    }:

                        self._error(
                            errors,
                            row_index,
                            "collection_type",
                            (
                                "field_type "
                                "'scanner_result' "
                                "requires collection_type "
                                "'automated' or 'hybrid'."
                            ),
                        )

                    if not scanner_key:

                        self._error(
                            errors,
                            row_index,
                            "scanner_key",
                            (
                                "scanner_key is required "
                                "when field_type is "
                                "scanner_result."
                            ),
                        )

                # ---------------------------------------------
                # SCANNER VALIDATION
                # ---------------------------------------------

                if scanner_key:

                    scanner = scanners.get(
                        scanner_key.lower()
                    )

                    if not scanner:

                        self._error(
                            errors,
                            row_index,
                            "scanner_key",
                            (
                                f"Active scanner "
                                f"'{scanner_key}' "
                                f"does not exist."
                            ),
                        )

            # -------------------------------------------------
            # STORE VALIDATED DATA
            # -------------------------------------------------

            validated_rows.append({

                "row_number": row_index,

                "domain_name": domain_name,

                # NEW
                "domain_description": (
                    domain_description
                ),

                "clause": clause,

                "description": description,

                "version": version,

                "status": status_value,

                "application_types": (
                    resolved_application_types
                ),

                "evidence_name": evidence_name,

                "evidence_description": (
                    evidence_description
                ),

                "collection_type": (
                    collection_type
                ),

                "data_provider": (
                    data_provider
                ),

                "field_type": field_type,

                "scanner": scanner,

                "severity": severity,

                "is_required": is_required,

                "order": order_value,

                "guidance": guidance,

                "dpdp_reference": (
                    dpdp_reference
                ),
            })

        # =====================================================
        # STOP IF VALIDATION FAILED
        # =====================================================

        if errors:

            return Response(
                {
                    "success": False,
                    "message": (
                        "Validation failed. "
                        "No records were created."
                    ),
                    "errors": errors,
                    "total_errors": len(errors),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # =====================================================
        # DATABASE SAVE
        # =====================================================

        created_checklists = 0
        updated_checklists = 0

        created_evidence = 0
        updated_evidence = 0

        created_mappings = 0
        created_domains = 0
        updated_domains = 0

        try:

            with transaction.atomic():

                # =================================================
                # CREATE / UPDATE DOMAINS
                # =================================================

                for item in validated_rows:

                    domain_key = (
                        item["domain_name"]
                        .strip()
                        .lower()
                    )

                    domain = existing_domains.get(
                        domain_key
                    )

                    # ---------------------------------------------
                    # CREATE DOMAIN
                    # ---------------------------------------------

                    if not domain:

                        domain = (
                            ChecklistDomain.objects.create(
                                name=item["domain_name"],
                                description=(
                                    item[
                                        "domain_description"
                                    ]
                                ),
                            )
                        )

                        existing_domains[
                            domain_key
                        ] = domain

                        created_domains += 1

                    # ---------------------------------------------
                    # UPDATE DOMAIN DESCRIPTION
                    #
                    # Only update when the existing domain has
                    # no description.
                    # ---------------------------------------------

                    elif (
                        not domain.description
                        and item[
                            "domain_description"
                        ]
                    ):

                        domain.description = (
                            item[
                                "domain_description"
                            ]
                        )

                        domain.save(
                            update_fields=[
                                "description",
                                "updated_at",
                            ]
                        )

                        updated_domains += 1

                # =================================================
                # CREATE / UPDATE CHECKLISTS
                # =================================================

                for item in validated_rows:

                    domain = existing_domains[
                        item["domain_name"]
                        .strip()
                        .lower()
                    ]

                    # ---------------------------------------------
                    # CHECKLIST ITEM
                    # ---------------------------------------------

                    checklist, created = (
                        ChecklistItem.objects.update_or_create(

                            domain=domain,

                            clause=item[
                                "clause"
                            ],

                            version=item[
                                "version"
                            ],

                            defaults={
                                "description": (
                                    item[
                                        "description"
                                    ]
                                ),

                                "status": (
                                    item[
                                        "status"
                                    ]
                                ),
                            },
                        )
                    )

                    if created:

                        created_checklists += 1

                    else:

                        updated_checklists += 1

                    # ---------------------------------------------
                    # APPLICATION TYPES
                    # ---------------------------------------------

                    if item[
                        "application_types"
                    ]:

                        checklist.application_types.set(
                            item[
                                "application_types"
                            ]
                        )

                    # =================================================
                    # EVIDENCE
                    # =================================================

                    if item["evidence_name"]:

                        evidence_defaults = {

                            "description": (
                                item[
                                    "evidence_description"
                                ]
                            ),

                            "collection_type": (
                                item[
                                    "collection_type"
                                ]
                            ),

                            "data_provider": (
                                item[
                                    "data_provider"
                                ]
                            ),

                            "field_type": (
                                item[
                                    "field_type"
                                ]
                            ),

                            "scanner": (
                                item[
                                    "scanner"
                                ]
                            ),

                            "is_active": True,
                        }

                        evidence, evidence_created = (
                            Evidence.objects.update_or_create(

                                name=item[
                                    "evidence_name"
                                ],

                                defaults=evidence_defaults,
                            )
                        )

                        if evidence_created:

                            created_evidence += 1

                        else:

                            updated_evidence += 1

                        # -----------------------------------------
                        # CHECKLIST ↔ EVIDENCE
                        # -----------------------------------------

                        mapping, mapping_created = (
                            ChecklistEvidence.objects.update_or_create(

                                checklist=checklist,

                                evidence=evidence,

                                defaults={

                                    "severity": (
                                        item[
                                            "severity"
                                        ]
                                    ),

                                    "is_required": (
                                        item[
                                            "is_required"
                                        ]
                                    ),

                                    "order": (
                                        item[
                                            "order"
                                        ]
                                    ),

                                    "guidance": (
                                        item[
                                            "guidance"
                                        ]
                                    ),

                                    "dpdp_reference": (
                                        item[
                                            "dpdp_reference"
                                        ]
                                    ),
                                },
                            )
                        )

                        if mapping_created:

                            created_mappings += 1

                # =================================================
                # PUBLISHED DATE
                # =================================================

                published_items = (
                    ChecklistItem.objects.filter(
                        status="published",
                        published_at__isnull=True,
                    )
                )

                published_items.update(
                    published_at=timezone.now()
                )

        except Exception as exc:

            return Response(
                {
                    "success": False,
                    "message": (
                        "Database error. "
                        "No records were created "
                        "or updated."
                    ),
                    "error": str(exc),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # =====================================================
        # SUCCESS RESPONSE
        # =====================================================

        return Response(
            {
                "success": True,

                "message": (
                    "Checklist bulk upload "
                    "completed successfully."
                ),

                "summary": {

                    "total_rows": len(rows),

                    "domains_created": (
                        created_domains
                    ),

                    "domains_updated": (
                        updated_domains
                    ),

                    "checklists_created": (
                        created_checklists
                    ),

                    "checklists_updated": (
                        updated_checklists
                    ),

                    "evidence_created": (
                        created_evidence
                    ),

                    "evidence_updated": (
                        updated_evidence
                    ),

                    "checklist_evidence_created": (
                        created_mappings
                    ),
                },
            },
            status=status.HTTP_200_OK,
        )





class AIChecklistEvaluationAPIView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request, public_audit_id):

        # ---------------------------------------------------------
        # 1. Validate audit
        # ---------------------------------------------------------

        audit = get_object_or_404(
            Audit,
            public_audit_id=public_audit_id,
        )

        # ---------------------------------------------------------
        # 2. Check published checklist exists
        # ---------------------------------------------------------

        checklist_exists = (
            ChecklistItem.objects
            .filter(
                status="published",
                application_types=audit.application.type,
            )
            .exists()
        )

        if not checklist_exists:
            return Response(
                {
                    "success": False,
                    "error": (
                        "No published checklist found "
                        "for this application type."
                    ),
                    "public_audit_id": public_audit_id,
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        # ---------------------------------------------------------
        # 3. Prevent duplicate simultaneous jobs
        # ---------------------------------------------------------

        try:

            job = audit.ai_evaluation_job

            if job.status in ("QUEUED", "RUNNING"):

                return Response(
                    {
                        "success": True,
                        "message": (
                            "AI evaluation is already "
                            "queued or running."
                        ),
                        "public_audit_id": public_audit_id,
                        "status": job.status,
                        "task_id": None,
                    },
                    status=status.HTTP_202_ACCEPTED,
                )

        except AIEvaluationJob.DoesNotExist:
            pass

        # ---------------------------------------------------------
        # 4. Create / reset AI job
        # ---------------------------------------------------------

        job, created = AIEvaluationJob.objects.get_or_create(
            audit=audit,
            defaults={
                "status": "QUEUED",
                "error_message": None,
                "results_count": 0,
            },
        )

        if not created:

            job.status = "QUEUED"
            job.error_message = None
            job.results_count = 0
            job.started_at = None
            job.completed_at = None

            job.save(
                update_fields=[
                    "status",
                    "error_message",
                    "results_count",
                    "started_at",
                    "completed_at",
                    "updated_at",
                ]
            )

        # ---------------------------------------------------------
        # 5. Queue Celery AI evaluation
        # ---------------------------------------------------------

        try:

            task = run_ai_evaluation.delay(
                public_audit_id
            )

        except Exception as exc:

            job.status = "FAILED"
            job.error_message = str(exc)

            job.save(
                update_fields=[
                    "status",
                    "error_message",
                    "updated_at",
                ]
            )

            return Response(
                {
                    "success": False,
                    "public_audit_id": public_audit_id,
                    "error": (
                        "Unable to queue AI evaluation."
                    ),
                    "details": str(exc),
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        # ---------------------------------------------------------
        # 6. Return immediately
        # ---------------------------------------------------------

        return Response(
            {
                "success": True,
                "message": (
                    "AI evaluation queued successfully."
                ),
                "public_audit_id": public_audit_id,
                "status": "QUEUED",
                "task_id": task.id,
            },
            status=status.HTTP_202_ACCEPTED,
        )

class AIEvaluationStatusAPIView(APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request, public_audit_id):

        audit = get_object_or_404(
            Audit,
            public_audit_id=public_audit_id,
        )

        try:

            job = audit.ai_evaluation_job

        except AIEvaluationJob.DoesNotExist:

            return Response(
                {
                    "success": True,
                    "public_audit_id": public_audit_id,
                    "status": "NOT_STARTED",
                    "results_count": 0,
                }
            )

        return Response(
            {
                "success": True,
                "public_audit_id": public_audit_id,
                "status": job.status,
                "results_count": job.results_count,
                "error": job.error_message,
                "started_at": job.started_at,
                "completed_at": job.completed_at,
            }
        )


class AutomatedChecklistEvaluationAPIView(APIView):

    permission_classes = [IsAuthenticated]

    DPACOMPASS_BASE_URL = "http://127.0.0.1:8001"

    def post(self, request, public_audit_id):

        # =====================================================
        # 1. GET AUDIT
        # =====================================================

        audit = get_object_or_404(
            Audit,
            public_audit_id=public_audit_id,
        )

        # =====================================================
        # 2. GET PUBLISHED CHECKLISTS
        # =====================================================

        checklist_items = list(
            ChecklistItem.objects
            .filter(
                status="published",
                application_types=audit.application.type,
            )
            .select_related("domain")
            .prefetch_related(
                "evidence_mappings__evidence"
            )
            .distinct()
            .order_by("id")
        )

        if not checklist_items:

            return Response(
                {
                    "success": False,
                    "message": "No published checklist items found for this application type.",
                    "public_audit_id": public_audit_id,
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        # =====================================================
        # 3. GET CONSOLIDATED AUDIT JSON
        # =====================================================

        try:

            response = requests.get(
                f"{self.DPACOMPASS_BASE_URL}"
                f"/api/audits/result/"
                f"{public_audit_id}/",

                headers={
                    "Authorization": request.headers.get(
                        "Authorization",
                        ""
                    )
                },

                timeout=30,
            )

        except requests.RequestException as exc:

            return Response(
                {
                    "success": False,
                    "message": "Unable to retrieve consolidated audit result.",
                    "error": str(exc),
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if response.status_code != 200:

            return Response(
                {
                    "success": False,
                    "message": "Consolidated audit result API returned an error.",
                    "status_code": response.status_code,
                    "response": response.text,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        consolidated_data = response.json()

        # =====================================================
        # 4. RUN DETERMINISTIC RULE ENGINE
        # =====================================================

        results = evaluate_all_checklists(
            checklist_items,
            consolidated_data,
        )

        # =====================================================
        # 5. SAVE RESULTS
        # =====================================================

        saved_results = []

        for result in results:

            checklist = next(
                (
                    item
                    for item in checklist_items
                    if item.id == result["checklist_id"]
                ),
                None,
            )

            if not checklist:
                continue

            automated_result, created = (
                AutomatedChecklistResult.objects.update_or_create(
                    audit=audit,
                    checklist=checklist,

                    defaults={
                        "value": result["value"],

                        "confidence": result.get(
                            "confidence"
                        ),

                        "reason": result.get(
                            "reason",
                            "",
                        ),

                        "evidence": result.get(
                            "evidence",
                            [],
                        ),

                        "rule_name": result.get(
                            "rule_name",
                            "",
                        ),
                    },
                )
            )

            saved_results.append(
                {
                    "id": automated_result.id,
                    "checklist_id": checklist.id,
                    "clause": checklist.clause,
                    "domain": checklist.domain.name,

                    "value": automated_result.value,
                    "confidence": automated_result.confidence,
                    "reason": automated_result.reason,
                    "evidence": automated_result.evidence,
                    "rule_name": automated_result.rule_name,

                    "created": created,
                }
            )

        # =====================================================
        # 6. RESPONSE
        # =====================================================

        return Response(
            {
                "success": True,

                "message": (
                    "Deterministic checklist evaluation completed."
                ),

                "audit": {
                    "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                },

                "summary": {
                    "total_checklists": len(checklist_items),
                    "evaluated": len(saved_results),
                },

                "results": saved_results,
            },

            status=status.HTTP_200_OK,
        )






class ExcelChecklistEvaluationAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, public_audit_id):
        # 1. Verify the audit.
        try:
            audit = Audit.objects.get(public_audit_id=public_audit_id)
        except Audit.DoesNotExist:
            return Response(
                {
                    "success": False,
                    "message": "Audit not found.",
                    "public_audit_id": public_audit_id,
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        # 2. Use the temporary workbook as the single source for both
        # checklist questions and remediation suggestions.
        excel_filename = "DPDP_Compliance_Audit_checklist_8.3_temp.xlsx"
        excel_path = os.path.join(
            settings.BASE_DIR,
            "checklists",
            "data",
            excel_filename,
        )

        if not os.path.exists(excel_path):
            return Response(
                {
                    "success": False,
                    "message": "Checklist Excel file not found.",
                    "path": excel_path,
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            workbook = load_workbook(
                excel_path,
                data_only=True,
                read_only=True,
            )
            if "DPDP Audit Checklist" not in workbook.sheetnames:
                workbook.close()
                return Response(
                    {
                        "success": False,
                        "message": (
                            "Worksheet 'DPDP Audit Checklist' not found "
                            "in checklist Excel."
                        ),
                    },
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )
            sheet = workbook["DPDP Audit Checklist"]
        except Exception as exc:
            return Response(
                {
                    "success": False,
                    "message": "Unable to read checklist Excel.",
                    "error": str(exc),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        # 3. Fetch consolidated scanner/audit data.
        try:
            response = requests.get(
                f"http://127.0.0.1:8001/api/audits/result/{public_audit_id}/",
                headers={
                    "Authorization": request.headers.get("Authorization", "")
                },
                timeout=60,
            )
        except requests.RequestException as exc:
            workbook.close()
            return Response(
                {
                    "success": False,
                    "message": "Unable to retrieve consolidated audit result.",
                    "error": str(exc),
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if response.status_code != 200:
            workbook.close()
            return Response(
                {
                    "success": False,
                    "message": "Consolidated audit result could not be retrieved.",
                    "status_code": response.status_code,
                    "response": response.text,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        try:
            consolidated_json = response.json()
        except ValueError:
            workbook.close()
            return Response(
                {
                    "success": False,
                    "message": "Consolidated audit result is not valid JSON.",
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        status_labels = {
            "PASS": "Compliance",
            "FAIL": "Non-Compliance",
            "PARTIAL_COMPLIANCE": "Partial Compliance",
            "NOT_EVALUATED": "Not Evaluated",
            "NOT_APPLICABLE": "Not Applicable",
        }

        checklist_results = []
        try:
            # Row 5 is the header; checklist records start on row 6.
            for row_number in range(6, sheet.max_row + 1):
                checklist_no = sheet.cell(row_number, 1).value
                compliance_area = sheet.cell(row_number, 2).value
                dpdp_clause = sheet.cell(row_number, 3).value
                question = sheet.cell(row_number, 4).value
                level = sheet.cell(row_number, 5).value
                evidence_to_check = sheet.cell(row_number, 6).value
                remediation_suggestion = sheet.cell(row_number, 10).value

                # Skip section headings and other non-checklist rows.
                if isinstance(checklist_no, float) and checklist_no.is_integer():
                    checklist_no = int(checklist_no)
                if not isinstance(checklist_no, int):
                    continue

                result = evaluate_excel_checklist(
                    checklist_no=checklist_no,
                    checklist_code=compliance_area,
                    question=question,
                    evidence_to_check=evidence_to_check,
                    consolidated_data=consolidated_json,
                )

                raw_status = str(result.get("value", "NOT_EVALUATED")).upper()
                if raw_status not in status_labels:
                    raw_status = "NOT_EVALUATED"

                # Suggestions are included only for failed or partially
                # compliant checklist items.
                suggestion = ""
                if raw_status in ("FAIL", "PARTIAL_COMPLIANCE") and remediation_suggestion:
                    suggestion = str(remediation_suggestion).strip()

                checklist_results.append(
                    {
                        "checklist_no": checklist_no,
                        "checklist_code": compliance_area,
                        "compliance_area": compliance_area,
                        "dpdp_clause": dpdp_clause,
                        "question": question,
                        "level": level,
                        "evidence_to_check": evidence_to_check,
                        "compliance_status": raw_status,
                        "compliance_label": status_labels[raw_status],
                        "reason": result.get("reason", ""),
                        "evidence": result.get("evidence", []),
                        "rule_name": result.get("rule_name"),
                        "remediation_suggestion": suggestion,
                    }
                )
        except Exception as exc:
            return Response(
                {
                    "success": False,
                    "message": "Checklist evaluation failed.",
                    "error": str(exc),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        finally:
            workbook.close()

        # 4. Summarize checklist outcomes.
        summary = {
            "total_checklists": len(checklist_results),
            "compliance": 0,
            "non_compliance": 0,
            "partial_compliance": 0,
            "not_evaluated": 0,
            "not_applicable": 0,
        }

        for item in checklist_results:
            value = item["compliance_status"]
            if value == "PASS":
                summary["compliance"] += 1
            elif value == "FAIL":
                summary["non_compliance"] += 1
            elif value == "PARTIAL_COMPLIANCE":
                summary["partial_compliance"] += 1
            elif value == "NOT_APPLICABLE":
                summary["not_applicable"] += 1
            else:
                summary["not_evaluated"] += 1

        return Response(
            {
                "success": True,
                "audit": {
                    "audit_id": audit.id,
                    "public_audit_id": audit.public_audit_id,
                },
                "checklist": {
                    "file": excel_filename,
                    "sheet": "DPDP Audit Checklist",
                },
                "summary": summary,
                "results": checklist_results,
                "consolidated_data": consolidated_json,
            },
            status=status.HTTP_200_OK,
        )






import json

from collections import OrderedDict

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from django.utils import timezone
from django.core.serializers.json import DjangoJSONEncoder

from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated

from applications.models import Application
from .models import (
    Audit,
    AuditReport,
    AuditorChecklistResponse,
    ChecklistItem,
)




class DPDPHTMLAuditReportAPIView(APIView):

    permission_classes = [IsAuthenticated]

    STATUS_LABELS = {
        "COMPLIANCE": "Compliant",
        "NON_COMPLIANCE": "Non-Compliant",
        "PARTIAL": "Partial-Compliance",
        "NOT_EVALUATED": "Not Evaluated",
        "NOT_APPLICABLE": "Not Applicable",
        "REVIEW": "Review",
    }

    STATUS_CSS = {
        "COMPLIANCE": "compliant",
        "NON_COMPLIANCE": "non-compliant",
        "PARTIAL": "partial",
        "NOT_EVALUATED": "pending",
        "NOT_APPLICABLE": "na",
        "REVIEW": "review",
    }

    # ======================================================
    # 1. CALCULATE OVERALL CHECKLIST STATUS
    # ======================================================

    def calculate_checklist_status(self, statuses):

        statuses = [
            str(status or "NOT_EVALUATED").strip().upper()
            for status in statuses
        ]

        if not statuses:
            return "NOT_EVALUATED"

        if "NON_COMPLIANCE" in statuses:
            return "NON_COMPLIANCE"

        if "PARTIAL" in statuses:
            return "PARTIAL"

        if "REVIEW" in statuses:
            return "REVIEW"

        if "NOT_EVALUATED" in statuses:
            return "NOT_EVALUATED"

        if all(status == "NOT_APPLICABLE" for status in statuses):
            return "NOT_APPLICABLE"

        return "COMPLIANCE"

    # ======================================================
    # 2. GET HTML AUDIT REPORT
    # ======================================================

    def get(self, request, public_audit_id):

        # --------------------------------------------------
        # GET AUDIT AND APPLICATION
        # --------------------------------------------------

        audit = get_object_or_404(
            Audit.objects.select_related(
                "application",
                "application__type",
            ),
            public_audit_id=public_audit_id,
        )

        application = audit.application

        # --------------------------------------------------
        # GET PUBLISHED CHECKLIST ITEMS AND SUBCHECKS
        # --------------------------------------------------

        checklist_items = (
            ChecklistItem.objects
            .select_related("domain")
            .prefetch_related(
                Prefetch(
                    "sub_checks",
                    queryset=SubCheck.objects.select_related(
                        "source_module"
                    ).order_by("id"),
                )
            )
            .filter(
                status="published",
                application_types=application.type,
            )
            .order_by(
                "domain__name",
                "code",
                "id",
            )
            .distinct()
        )

        # --------------------------------------------------
        # GET AUDITOR SUBCHECK RESPONSES
        # --------------------------------------------------

        responses = (
            AuditorSubCheckResponse.objects
            .select_related(
                "sub_check",
                "sub_check__source_module",
                "auditor",
            )
            .filter(audit=audit)
        )

        response_map = {
            response.sub_check_id: response
            for response in responses
        }

        # --------------------------------------------------
        # GET CHECKLIST-LEVEL AUDITOR RESPONSES
        # Used only for published checklists that have no subchecks.
        # --------------------------------------------------

        checklist_responses = (
            AuditorChecklistResponse.objects
            .select_related("checklist", "domain", "auditor")
            .filter(audit=audit)
        )

        checklist_response_map = {
            response.checklist_id: response
            for response in checklist_responses
        }

        # --------------------------------------------------
        # INITIALIZE SUMMARY
        # --------------------------------------------------

        summary = {
            "total": 0,
            "COMPLIANCE": 0,
            "NON_COMPLIANCE": 0,
            "PARTIAL": 0,
            "NOT_EVALUATED": 0,
            "NOT_APPLICABLE": 0,
            "REVIEW": 0,
            "no_subchecks_configured": 0,
        }

        results = []

        # --------------------------------------------------
        # BUILD REPORT RESULTS
        # --------------------------------------------------

        for index, checklist in enumerate(
            checklist_items,
            start=1,
        ):

            subchecks = list(checklist.sub_checks.all())

            subcheck_results = []
            subcheck_statuses = []

            # ==================================================
            # CASE 1: CHECKLIST-LEVEL ASSESSMENT (NO SUBCHECKS)
            # ==================================================

            if not subchecks:

                # This checklist is assessed directly through
                # AuditorChecklistResponse, matching the existing
                # auditor-responses GET/POST API behaviour.
                summary["no_subchecks_configured"] += 1

                checklist_response = checklist_response_map.get(
                    checklist.id
                )

                source_status = (
                    str(checklist_response.status).strip().upper()
                    if checklist_response and checklist_response.status
                    else "NOT_EVALUATED"
                )

                if source_status not in self.STATUS_LABELS:
                    source_status = "NOT_EVALUATED"

                # Include every published checklist in the assessment
                # denominator, whether it is assessed via subchecks or
                # directly at checklist level.
                summary["total"] += 1
                summary[source_status] += 1

                # Build an absolute evidence URL for the HTML report.
                evidence = None
                if checklist_response and checklist_response.evidence:
                    try:
                        evidence = request.build_absolute_uri(
                            checklist_response.evidence.url
                        )
                    except Exception:
                        evidence = str(checklist_response.evidence)

                comment = (
                    checklist_response.comment or ""
                    if checklist_response else ""
                )

                if source_status in [
                    "COMPLIANCE",
                    "NOT_EVALUATED",
                    "NOT_APPLICABLE",
                ]:
                    remediation = ""
                else:
                    remediation = checklist.remedial_suggestion or ""

                results.append({
                    "checklist_no": index,
                    "checklist_code": (
                        checklist.code or "Code unavailable"
                    ),
                    "compliance_area": (
                        checklist.domain.name
                        if checklist.domain else "Other"
                    ),
                    "domain": (
                        checklist.domain.name
                        if checklist.domain else "Other"
                    ),
                    "dpdp_clause": checklist.clause,
                    "question": checklist.description,
                    "level": (
                        getattr(checklist, "level", None) or "—"
                    ),

                    # Status comes from the saved checklist-level response.
                    "status": source_status,
                    "compliance_status": source_status,
                    "compliance_label": self.STATUS_LABELS[source_status],
                    "status_css": self.STATUS_CSS[source_status],

                    "reason": comment or (
                        "No checklist-level auditor response has been recorded."
                        if not checklist_response else ""
                    ),
                    "finding": comment or (
                        "No checklist-level auditor response has been recorded."
                        if not checklist_response else ""
                    ),
                    "comment": comment,
                    "evidence": evidence,
                    "consent_evidence": (
                        checklist_response.consent_evidence or []
                        if checklist_response else []
                    ),

                    "subchecks": [],
                    "subcheck_total": 0,
                    "subcheck_responses_recorded": 0,
                    "subcheck_responses_pending": 0,

                    "remediation_suggestion": remediation,
                    "suggested_remediation": remediation,

                    "response_recorded": bool(checklist_response),
                    "response_id": (
                        checklist_response.id
                        if checklist_response else None
                    ),
                    "auditor": (
                        checklist_response.auditor.username
                        if checklist_response and checklist_response.auditor
                        else None
                    ),
                    "created_at": (
                        checklist_response.created_at
                        if checklist_response else None
                    ),
                    "updated_at": (
                        checklist_response.updated_at
                        if checklist_response else None
                    ),
                    "no_subchecks_configured": True,
                })

                continue

            # ==================================================
            # CASE 2: PROCESS CONFIGURED SUBCHECKS
            # ==================================================

            for subcheck in subchecks:

                response = response_map.get(subcheck.id)

                # ----------------------------------------------
                # STATUS
                # ----------------------------------------------

                if response and response.status:

                    subcheck_status = str(
                        response.status
                    ).strip().upper()

                else:

                    subcheck_status = "NOT_EVALUATED"

                if subcheck_status not in self.STATUS_LABELS:

                    subcheck_status = "NOT_EVALUATED"

                subcheck_statuses.append(subcheck_status)

                # ----------------------------------------------
                # EVIDENCE
                # ----------------------------------------------

                evidence = None

                if response and response.evidence:

                    try:
                        evidence = response.evidence.url

                    except Exception:
                        evidence = str(response.evidence)

                # ----------------------------------------------
                # CONSENT EVIDENCE
                # ----------------------------------------------

                consent_evidence = []

                if response and response.consent_evidence:
                    consent_evidence = response.consent_evidence

                # ----------------------------------------------
                # BUILD SUBCHECK RESULT
                # ----------------------------------------------

                subcheck_results.append({

                    "subcheck_id": subcheck.id,

                    "subcheck_name": subcheck.name,

                    "evaluation_mode": subcheck.evaluation_mode,

                    "source_module": (
                        subcheck.source_module.name
                        if subcheck.source_module
                        else None
                    ),

                    "status": subcheck_status,

                    "compliance_status": subcheck_status,

                    "compliance_label": self.STATUS_LABELS[
                        subcheck_status
                    ],

                    "status_css": self.STATUS_CSS[
                        subcheck_status
                    ],

                    "comment": (
                        response.comment or ""
                        if response
                        else ""
                    ),

                    "evidence": evidence,

                    "consent_evidence": consent_evidence,

                    "response_recorded": bool(response),

                    "response_id": (
                        response.id
                        if response
                        else None
                    ),

                    "auditor": (
                        response.auditor.username
                        if response and response.auditor
                        else None
                    ),

                    "created_at": (
                        response.created_at
                        if response
                        else None
                    ),

                    "updated_at": (
                        response.updated_at
                        if response
                        else None
                    ),

                })

            # ==================================================
            # CALCULATE OVERALL CHECKLIST STATUS
            # ==================================================

            source_status = self.calculate_checklist_status(
                subcheck_statuses
            )

            # ==================================================
            # UPDATE COMPLIANCE SUMMARY
            # ==================================================

            summary["total"] += 1
            summary[source_status] += 1

            # ==================================================
            # COMBINE FINDINGS
            # ==================================================

            comments = [
                item["comment"]
                for item in subcheck_results
                if item["comment"]
            ]

            finding = (
                "; ".join(comments)
                if comments
                else "No finding/comment has been recorded."
            )

            # ==================================================
            # REMEDIATION
            # ==================================================

            if source_status in [
                "COMPLIANCE",
                "NOT_EVALUATED",
                "NOT_APPLICABLE",
            ]:

                remediation = ""

            else:

                remediation = (
                    checklist.remedial_suggestion or ""
                )

            # ==================================================
            # RESPONSE INFORMATION
            # ==================================================

            recorded_subchecks = [
                item
                for item in subcheck_results
                if item["response_recorded"]
            ]

            checklist_response_recorded = bool(
                recorded_subchecks
            )

            # ==================================================
            # BUILD CHECKLIST RESULT
            # ==================================================

            results.append({

                "checklist_no": index,

                "checklist_code": (
                    checklist.code or "Code unavailable"
                ),

                "compliance_area": (
                    checklist.domain.name
                    if checklist.domain
                    else "Other"
                ),

                "domain": (
                    checklist.domain.name
                    if checklist.domain
                    else "Other"
                ),

                "dpdp_clause": checklist.clause,

                "question": checklist.description,

                "level": (
                    getattr(checklist, "level", None)
                    or "—"
                ),

                # Overall status calculated from subchecks.

                "status": source_status,

                "compliance_status": source_status,

                "compliance_label": self.STATUS_LABELS[
                    source_status
                ],

                "status_css": self.STATUS_CSS[
                    source_status
                ],

                # Findings

                "reason": finding,

                "finding": finding,

                "comment": finding,

                # Individual subchecks

                "subchecks": subcheck_results,

                "subcheck_total": len(subcheck_results),

                "subcheck_responses_recorded": len(
                    recorded_subchecks
                ),

                "subcheck_responses_pending": (
                    len(subcheck_results)
                    - len(recorded_subchecks)
                ),

                # Remediation

                "remediation_suggestion": remediation,

                "suggested_remediation": remediation,

                # Response information

                "response_recorded": checklist_response_recorded,

                "response_id": None,

                "auditor": None,

                "created_at": None,

                "updated_at": None,

                "no_subchecks_configured": False,

            })

        # ======================================================
        # 3. DOMAIN-WISE GROUPING
        # ======================================================

        domain_groups = OrderedDict()

        for item in results:

            domain_name = item["domain"] or "Other"

            if domain_name not in domain_groups:
                domain_groups[domain_name] = []

            domain_groups[domain_name].append(item)

        # ======================================================
        # 4. RESPONSE COUNTS
        # ======================================================

        responses_recorded = (
            summary["COMPLIANCE"]
            + summary["NON_COMPLIANCE"]
            + summary["PARTIAL"]
            + summary["NOT_APPLICABLE"]
            + summary["REVIEW"]
        )

        responses_pending = summary["NOT_EVALUATED"]

        no_subchecks_configured = summary[
            "no_subchecks_configured"
        ]

        # ======================================================
        # 5. OVERALL OBSERVATION
        # ======================================================

        if summary["total"] == 0:

            overall_observation = (
                "No published checklist items were found "
                "for this application."
            )

        elif responses_pending == summary["total"]:

            overall_observation = (
                "The assessment has not yet recorded auditor responses "
                "for any checklist requirement."
            )

        elif responses_pending > 0:

            overall_observation = (
                "The assessment is currently in progress. "
                f"{responses_recorded} checklist assessments have "
                f"been recorded and {responses_pending} checklist "
                "requirements remain not evaluated."
            )

        else:

            overall_observation = (
                "All published checklist requirements have recorded "
                "assessment responses."
            )

        if no_subchecks_configured > 0:

            overall_observation += (
                f" {no_subchecks_configured} checklist items have no "
                "subchecks configured and are assessed directly at "
                "checklist level."
            )

        # ======================================================
        # 6. REPORT DATA
        # ======================================================

        generated_at = timezone.now()

        report_data = {

            "success": True,

            "audit": {

                "id": audit.id,

                "public_audit_id": audit.public_audit_id,

                "assessment_date": audit.created_at,

                "registration_date": audit.created_at,

                "organization_name": (
                    getattr(application, "department", "")
                    or getattr(application, "name", "")
                    or ""
                ),

                "url": (
                    getattr(application, "url", "")
                    or ""
                ),

            },

            "summary": {

                "total": summary["total"],

                "responses_recorded": responses_recorded,

                "responses_pending": responses_pending,

                "compliance": summary["COMPLIANCE"],

                "non_compliance": summary["NON_COMPLIANCE"],

                "partial": summary["PARTIAL"],

                "review": summary["REVIEW"],

                "not_evaluated": summary["NOT_EVALUATED"],

                "not_applicable": summary["NOT_APPLICABLE"],

                "no_subchecks_configured": (
                    no_subchecks_configured
                ),

                "overall_observation": overall_observation,

            },

            "results": results,

            "domain_groups": dict(domain_groups),

            "generated_at": generated_at,

        }

        # ======================================================
        # 7. TEMPLATE CONTEXT
        # ======================================================

        context = {

            "audit": audit,

            "application": application,

            "public_audit_id": audit.public_audit_id,

            "audited_website_url": (
                getattr(application, "url", "")
                or ""
            ),

            "organization_name": (
                getattr(application, "department", "")
                or getattr(application, "name", "")
                or ""
            ),

            "report_generated_at": generated_at,

            "report_data": report_data,

            "checklist": {
                "total": summary["total"],
            },

            "summary": report_data["summary"],

            "results": results,

            "domain_groups": domain_groups,

            "consolidated_data": {},

            "responses_recorded": responses_recorded,

            "responses_pending": responses_pending,

            "overall_observation": overall_observation,

        }

        # ======================================================
        # 8. RENDER HTML
        # ======================================================

        rendered_html = render_to_string(
            "checklists/dpdp_audit_report.html",
            context,
            request=request,
        )

        # ======================================================
        # 9. SAVE REPORT + UPDATE AUDIT + APPLICATION
        # ======================================================

        with transaction.atomic():

            saved_report, _ = AuditReport.objects.get_or_create(
                audit=audit,
            )

            saved_report.report_data = json.loads(
                json.dumps(
                    report_data,
                    cls=DjangoJSONEncoder,
                )
            )

            saved_report.rendered_html = rendered_html

            saved_report.error_message = ""

            saved_report.generated_at = generated_at

            if saved_report.status != "PUBLISHED":
                saved_report.status = "REPORT_GENERATED"

            saved_report.save()

            # UPDATE AUDIT STATUS

            audit.status = Audit.Status.REPORT_GENERATED

            audit.save(
                update_fields=[
                    "status",
                    "updated_at",
                ]
            )

            # UPDATE APPLICATION STATUS

            application.status = Application.Status.REPORT_GENERATED

            application.save(
                update_fields=[
                    "status",
                ]
            )

        # ======================================================
        # 10. RETURN HTML
        # ======================================================

        return HttpResponse(
            rendered_html,
            content_type="text/html; charset=utf-8",
            status=200,
        )









class FetchSavedAuditReportAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, public_audit_id):
        from .models import AuditReport

        # 1. Find the audit
        audit = get_object_or_404(
            Audit,
            public_audit_id=public_audit_id
        )

        # 2. Fetch the saved report
        report = AuditReport.objects.filter(
            audit=audit,
            status="REPORT_GENERATED"
        ).first()

        if not report:
            return Response(
                {
                    "success": False,
                    "message": "Report has not been generated yet.",
                    "public_audit_id": public_audit_id,
                    "report_status": "NOT_GENERATED",
                },
                status=404,
            )

        # 3. Check user role and access
        role = getattr(request.user, "role", None)

        is_admin = role in ["admin", "superadmin"]

        is_assigned_auditor = (
            role == "auditor"
            and audit.auditor_id == request.user.id
        )

        is_application_owner = (
            role == "auditee"
            and audit.application.owner_id == request.user.id
        )

        # 4. Application Owner can view only published reports
        can_view = (
            is_admin
            or is_assigned_auditor
            or (is_application_owner and report.published)
        )

        if not can_view:
            return Response(
                {
                    "success": False,
                    "message": "You do not have permission to view this report.",
                    "public_audit_id": public_audit_id,
                },
                status=403,
            )

        # 5. Return the stored JSON and HTML
        return Response(
            {
                "success": True,
                "public_audit_id": public_audit_id,
                "report_status": report.status,
                "published": report.published,
                "generated_at": report.generated_at,
                "report_data": report.report_data,
                "rendered_html": report.rendered_html,
            },
            status=200,
        )





@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def auditor_checklist_responses(request, public_audit_id):

    audit = get_object_or_404(
        Audit.objects.select_related(
            "auditor",
            "application__type",
        ),
        public_audit_id=public_audit_id,
    )

    # Verify assigned auditor
    if audit.auditor_id != request.user.id:
        return Response(
            {"detail": "You are not the assigned auditor for this audit."},
            status=status.HTTP_403_FORBIDDEN,
        )

    # ==========================================================
    # GET: FETCH CHECKLISTS AND THEIR APPLICABLE RESPONSES
    # ==========================================================

    if request.method == "GET":

        saved_subcheck_responses = (
            AuditorSubCheckResponse.objects.filter(
                audit=audit,
                auditor=request.user,
            )
        )

        checklist_items = (
            ChecklistItem.objects
            .filter(
                status="published",
                application_types=audit.application.type,
            )
            .select_related("domain")
            .prefetch_related(
                "application_types",
                Prefetch(
                    "sub_checks",
                    queryset=SubCheck.objects
                    .select_related("source_module")
                    .prefetch_related(
                        Prefetch(
                            "auditor_responses",
                            queryset=saved_subcheck_responses,
                        )
                    ),
                ),
            )
            #.order_by("domain__name", "code")
            .order_by(
                "domain__name",
                Substr("code", 1, 1),
                Cast(Substr("code", 2), IntegerField()),
            )
            .distinct()
        )

        # Fetch checklist-level responses
        checklist_responses = (
            AuditorChecklistResponse.objects.filter(
                audit=audit,
                auditor=request.user,
            ).select_related("checklist")
        )

        checklist_response_map = {
            item.checklist_id: item
            for item in checklist_responses
        }

        grouped_data = {}

        for checklist in checklist_items:

            domain_name = checklist.domain.name

            if domain_name not in grouped_data:
                grouped_data[domain_name] = {
                    "domain_id": checklist.domain_id,
                    "domain_name": domain_name,
                    "checklists": [],
                }

            sub_checks = list(checklist.sub_checks.all())

            subcheck_data = []

            # Determine response level dynamically
            has_subchecks = len(sub_checks) > 0

            if has_subchecks:

                # Subcheck-level responses
                for sub_check in sub_checks:

                    saved_response = (
                        sub_check.auditor_responses.all().first()
                    )

                    subcheck_data.append({
                        "subcheck_id": sub_check.id,
                        "name": sub_check.name,
                        "source_module": sub_check.source_module_id,
                        "evaluation_mode": sub_check.evaluation_mode,

                        "status": (
                            saved_response.status
                            if saved_response else None
                        ),

                        "comment": (
                            saved_response.comment or ""
                            if saved_response else ""
                        ),

                        "evidence": (
                            request.build_absolute_uri(
                                saved_response.evidence.url
                            )
                            if (
                                saved_response
                                and saved_response.evidence
                            )
                            else None
                        ),

                        "consent_evidence": (
                            saved_response.consent_evidence or []
                            if saved_response else []
                        ),
                    })

                # Ignore old checklist-level response for current
                # assessment. Do not delete the historical record.
                checklist_response = None

            else:

                # Checklist-level response
                checklist_response = checklist_response_map.get(
                    checklist.id
                )

            checklist_data = {
                "checklist_id": checklist.id,
                "code": checklist.code,
                "clause": checklist.clause,
                "description": checklist.description,
                "has_subchecks": has_subchecks,
                "sub_checks": subcheck_data,

                # Populated only when no subchecks exist
                "status": (
                    checklist_response.status
                    if checklist_response else None
                ),

                "comment": (
                    checklist_response.comment or ""
                    if checklist_response else ""
                ),

                "evidence": (
                    request.build_absolute_uri(
                        checklist_response.evidence.url
                    )
                    if (
                        checklist_response
                        and checklist_response.evidence
                    )
                    else None
                ),

                "consent_evidence": (
                    checklist_response.consent_evidence or []
                    if checklist_response else []
                ),
            }

            grouped_data[domain_name]["checklists"].append(
                checklist_data
            )

        return Response(
            {
                "public_audit_id": audit.public_audit_id,
                "application_url": audit.application.url,
                "domains": list(grouped_data.values()),
            },
            status=status.HTTP_200_OK,
        )

    # ==========================================================
    # POST: SAVE CHECKLIST-LEVEL OR SUBCHECK-LEVEL RESPONSE
    # ==========================================================

    subcheck_id = request.data.get("subcheck_id")
    checklist_id = request.data.get("checklist_id")

    response_status = request.data.get("status")
    comment = request.data.get("comment", "")
    evidence = request.FILES.get("evidence")

    # A request must target exactly one response level
    if bool(subcheck_id) == bool(checklist_id):
        return Response(
            {
                "detail": (
                    "Provide exactly one of subcheck_id "
                    "or checklist_id."
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    # ==========================================================
    # CASE 1: SUBCHECK-LEVEL RESPONSE
    # ==========================================================

    if subcheck_id:

        
        allowed_statuses = [
            choice[0]
            for choice in AuditorSubCheckResponse.STATUS_CHOICES
        ]

        if response_status not in allowed_statuses:
            return Response(
                {
                    "detail": (
                        "Invalid subcheck status. Allowed values: "
                        + ", ".join(allowed_statuses)
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )


        sub_check = get_object_or_404(
            SubCheck.objects.select_related(
                "checklist",
                "checklist__domain",
            ),
            id=subcheck_id,
            checklist__status="published",
            checklist__application_types=audit.application.type,
        )

        with transaction.atomic():

            auditor_response, created = (
                AuditorSubCheckResponse.objects.get_or_create(
                    audit=audit,
                    sub_check=sub_check,
                    defaults={
                        "auditor": request.user,
                        "status": response_status,
                        "comment": comment,
                        "evidence": evidence,
                    },
                )
            )

            if not created:

                auditor_response.auditor = request.user
                auditor_response.status = response_status
                auditor_response.comment = comment

                if evidence:
                    auditor_response.evidence = evidence

                auditor_response.save()

        return Response(
            {
                "response_level": "SUBCHECK",
                "subcheck_id": sub_check.id,
                "checklist_id": sub_check.checklist_id,
                "checklist_code": sub_check.checklist.code,
                "name": sub_check.name,
                "evaluation_mode": sub_check.evaluation_mode,
                "status": auditor_response.status,
                "comment": auditor_response.comment or "",
                "evidence": (
                    request.build_absolute_uri(
                        auditor_response.evidence.url
                    )
                    if auditor_response.evidence else None
                ),
                "consent_evidence": (
                    auditor_response.consent_evidence or []
                ),
            },
            status=(
                status.HTTP_201_CREATED
                if created else status.HTTP_200_OK
            ),
        )

    # ==========================================================
    # CASE 2: CHECKLIST-LEVEL RESPONSE
    # ==========================================================

    allowed_statuses = [
        choice[0]
        for choice in AuditorChecklistResponse.STATUS_CHOICES
    ]

    if response_status not in allowed_statuses:
        return Response(
            {
                "detail": (
                    "Invalid checklist status. Allowed values: "
                    + ", ".join(allowed_statuses)
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    checklist = get_object_or_404(
        ChecklistItem.objects.select_related("domain"),
        id=checklist_id,
        status="published",
        application_types=audit.application.type,
    )

    # Do not allow checklist-level response when subchecks exist
    if checklist.sub_checks.exists():
        return Response(
            {
                "detail": (
                    "This checklist has subchecks. "
                    "Submit responses against individual subchecks."
                ),
                "checklist_id": checklist.id,
                "response_level": "SUBCHECK",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    with transaction.atomic():

        auditor_response, created = (
            AuditorChecklistResponse.objects.get_or_create(
                audit=audit,
                checklist=checklist,
                defaults={
                    "domain": checklist.domain,
                    "auditor": request.user,
                    "status": response_status,
                    "comment": comment,
                    "evidence": evidence,
                },
            )
        )

        if not created:

            auditor_response.auditor = request.user
            auditor_response.domain = checklist.domain
            auditor_response.status = response_status
            auditor_response.comment = comment

            if evidence:
                auditor_response.evidence = evidence

            auditor_response.save()

    return Response(
        {
            "response_level": "CHECKLIST",
            "checklist_id": checklist.id,
            "checklist_code": checklist.code,
            "clause": checklist.clause,
            "status": auditor_response.status,
            "comment": auditor_response.comment or "",
            "evidence": (
                request.build_absolute_uri(
                    auditor_response.evidence.url
                )
                if auditor_response.evidence else None
            ),
            "consent_evidence": (
                auditor_response.consent_evidence or []
            ),
        },
        status=(
            status.HTTP_201_CREATED
            if created else status.HTTP_200_OK
        ),
    )



class ImportConsentChecklistAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, public_audit_id):

        # ---------------------------------------------------------
        # 1. GET AUDIT
        # ---------------------------------------------------------

        audit = get_object_or_404(
            Audit.objects.select_related(
                "auditor",
                "application__type",
            ),
            public_audit_id=public_audit_id,
        )

        if not audit.auditor:
            return Response(
                {
                    "success": False,
                    "message": "No auditor is assigned to this audit.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ---------------------------------------------------------
        # 2. CALL CONSENT MANAGEMENT
        # ---------------------------------------------------------

        consent_api_url = (
            f"{settings.CONSENT_MANAGEMENT_URL}"
            f"/api/checklist_assessment/audits/"
            f"{public_audit_id}/"
        )

        try:
            response = requests.get(
                consent_api_url,
                timeout=30,
            )

            response.raise_for_status()
            data = response.json()

        except requests.RequestException as exc:
            return Response(
                {
                    "success": False,
                    "message": (
                        "Unable to fetch Consent Management results."
                    ),
                    "error": str(exc),
                    "consent_api_url": consent_api_url,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        except ValueError:
            return Response(
                {
                    "success": False,
                    "message": (
                        "Consent Management API returned "
                        "invalid JSON."
                    ),
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        # ---------------------------------------------------------
        # 3. VALIDATE CONSENT RESPONSE
        # ---------------------------------------------------------

        if not data.get("success"):
            return Response(
                {
                    "success": False,
                    "message": (
                        "Consent Management API returned "
                        "success=false."
                    ),
                    "response": data,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        consent_results = data.get("results", [])

        if not isinstance(consent_results, list):
            return Response(
                {
                    "success": False,
                    "message": (
                        "Consent Management 'results' "
                        "must be a list."
                    ),
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        # ---------------------------------------------------------
        # 4. STATUS MAPPING
        # ---------------------------------------------------------

        status_mapping = {
            "COMPLIANT": "COMPLIANCE",
            "NON_COMPLIANT": "NON_COMPLIANCE",
            "PARTIALLY_COMPLIANT": "PARTIAL",
            "REVIEW": "REVIEW",
            "NOT_EVALUATED": "NOT_EVALUATED",
            "NOT_APPLICABLE": "NOT_APPLICABLE",
        }

        # ---------------------------------------------------------
        # 5. COUNTERS
        # ---------------------------------------------------------

        created_count = 0
        updated_count = 0
        saved_count = 0

        unmatched_codes = []
        invalid_statuses = []
        missing_codes = []

        # ---------------------------------------------------------
        # 6. SAVE INTO SAME TABLE AS AUDITOR
        # ---------------------------------------------------------

        with transaction.atomic():

            for item in consent_results:

                code = item.get("code")

                if not code:
                    missing_codes.append(item)
                    continue

                code = str(code).strip()

                source_status = str(
                    item.get("status", "")
                ).strip().upper()

                mapped_status = status_mapping.get(
                    source_status
                )

                if not mapped_status:
                    invalid_statuses.append(
                        {
                            "code": code,
                            "status": source_status,
                        }
                    )
                    continue

                # -------------------------------------------------
                # IMPORTANT:
                # SAME CHECKLIST FILTER AS AUDITOR GET
                # -------------------------------------------------

                checklist = (
                    ChecklistItem.objects
                    .select_related("domain")
                    .filter(
                        code=code,
                        status="published",
                        application_types=audit.application.type,
                    )
                    .first()
                )

                if not checklist:
                    unmatched_codes.append(code)
                    continue

                # -------------------------------------------------
                # CONSENT COMMENT
                # -------------------------------------------------

                comment = item.get("comment", "")

                # -------------------------------------------------
                # CONSENT EVIDENCE
                # -------------------------------------------------

                consent_evidence = item.get(
                    "evidence",
                    [],
                )

                # -------------------------------------------------
                # SAVE / UPDATE
                # -------------------------------------------------

                auditor_response, created = (
                    AuditorChecklistResponse.objects
                    .update_or_create(
                        audit=audit,
                        checklist=checklist,
                        defaults={
                            "domain": checklist.domain,
                            "auditor": audit.auditor,
                            "status": mapped_status,
                            "comment": comment,
                            "consent_evidence": (
                                consent_evidence
                            ),
                        },
                    )
                )

                if created:
                    created_count += 1
                else:
                    updated_count += 1

                saved_count += 1

        # ---------------------------------------------------------
        # 7. RESPONSE
        # ---------------------------------------------------------

        return Response(
            {
                "success": True,
                "public_audit_id": public_audit_id,

                "total_received": len(consent_results),

                "total_saved": saved_count,
                "total_created": created_count,
                "total_updated": updated_count,

                "unmatched_codes": unmatched_codes,

                "invalid_statuses": invalid_statuses,

                "missing_codes": missing_codes,
            },
            status=status.HTTP_200_OK,
        )

class ImportBreachChecklistAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, public_audit_id):

        # ---------------------------------------------------------
        # 1. GET DPACOMPASS AUDIT
        # ---------------------------------------------------------

        audit = get_object_or_404(
            Audit.objects.select_related(
                "auditor",
                "application__type",
            ),
            public_audit_id=public_audit_id,
        )

        if not audit.auditor:
            return Response(
                {
                    "success": False,
                    "message": "No auditor is assigned to this audit.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ---------------------------------------------------------
        # 2. CALL BREACH MANAGEMENT CHECKLIST REPORT API
        # ---------------------------------------------------------

        breach_management_url = (
            f"http://127.0.0.1:8002"
            f"/api/audits/{public_audit_id}"
            f"/checklist-report/"
        )

        try:
            response = requests.get(
                breach_management_url,
                timeout=30,
            )

            response.raise_for_status()
            data = response.json()

        except requests.RequestException as exc:
            return Response(
                {
                    "success": False,
                    "message": (
                        "Unable to fetch Breach Management "
                        "checklist results."
                    ),
                    "error": str(exc),
                    "breach_management_url": breach_management_url,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        except ValueError:
            return Response(
                {
                    "success": False,
                    "message": (
                        "Breach Management API returned "
                        "invalid JSON."
                    ),
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        # ---------------------------------------------------------
        # 3. VALIDATE BREACH RESPONSE
        # ---------------------------------------------------------

        if data.get("status") != "success":
            return Response(
                {
                    "success": False,
                    "message": (
                        "Breach Management checklist report "
                        "is not ready or returned an unsuccessful status."
                    ),
                    "response": data,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        breach_checklists = data.get("checklists", [])

        if not isinstance(breach_checklists, list):
            return Response(
                {
                    "success": False,
                    "message": (
                        "Breach Management 'checklists' "
                        "must be a list."
                    ),
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        # ---------------------------------------------------------
        # 4. STATUS MAPPING
        # ---------------------------------------------------------

        status_mapping = {
            "COMPLIANT": "COMPLIANCE",
            "NON_COMPLIANT": "NON_COMPLIANCE",
            "PARTIALLY_COMPLIANT": "PARTIAL",
            "REVIEW": "REVIEW",
            "NOT_EVALUATED": "NOT_EVALUATED",
            "NOT_APPLICABLE": "NOT_APPLICABLE",
        }

        # ---------------------------------------------------------
        # 5. COUNTERS
        # ---------------------------------------------------------

        created_count = 0
        updated_count = 0
        saved_count = 0

        unmatched_codes = []
        invalid_statuses = []
        missing_codes = []

        # ---------------------------------------------------------
        # 6. IMPORT CHECKLIST RESULTS
        # ---------------------------------------------------------

        with transaction.atomic():

            for item in breach_checklists:

                # -------------------------------------------------
                # CHECKLIST OBJECT
                # -------------------------------------------------

                checklist_data = item.get("checklist")

                if not isinstance(checklist_data, dict):
                    missing_codes.append(item)
                    continue

                # -------------------------------------------------
                # CHECKLIST CODE
                # -------------------------------------------------

                code = checklist_data.get("code")

                if not code:
                    missing_codes.append(item)
                    continue

                code = str(code).strip()

                # -------------------------------------------------
                # STATUS
                # -------------------------------------------------

                source_status = str(
                    checklist_data.get("status", "")
                ).strip().upper()

                mapped_status = status_mapping.get(
                    source_status
                )

                if not mapped_status:
                    invalid_statuses.append(
                        {
                            "code": code,
                            "status": source_status,
                        }
                    )
                    continue

                # -------------------------------------------------
                # COMMENT
                # -------------------------------------------------

                comment = checklist_data.get(
                    "comment",
                    "",
                )

                # -------------------------------------------------
                # EVIDENCE
                #
                # Current Breach checklist-report response does
                # not expose evidence separately.
                # Keep it empty for now.
                # -------------------------------------------------

                breach_evidence = []

                # -------------------------------------------------
                # MATCH DPACOMPASS CHECKLIST BY CODE
                # -------------------------------------------------

                checklist = (
                    ChecklistItem.objects
                    .select_related("domain")
                    .filter(
                        code=code,
                        status="published",
                        application_types=audit.application.type,
                    )
                    .first()
                )

                if not checklist:
                    unmatched_codes.append(code)
                    continue

                # -------------------------------------------------
                # SAVE / UPDATE DPACOMPASS RESPONSE
                # -------------------------------------------------

                auditor_response, created = (
                    AuditorChecklistResponse.objects
                    .update_or_create(
                        audit=audit,
                        checklist=checklist,
                        defaults={
                            "domain": checklist.domain,
                            "auditor": audit.auditor,
                            "status": mapped_status,
                            "comment": comment,
                            "consent_evidence": breach_evidence,
                        },
                    )
                )

                if created:
                    created_count += 1
                else:
                    updated_count += 1

                saved_count += 1

        # ---------------------------------------------------------
        # 7. RESPONSE
        # ---------------------------------------------------------

        return Response(
            {
                "success": True,
                "public_audit_id": public_audit_id,

                #"breach_management_url": breach_management_url,

                "total_received": len(breach_checklists),

                "total_saved": saved_count,
                "total_created": created_count,
                "total_updated": updated_count,

                "unmatched_codes": unmatched_codes,

                "invalid_statuses": invalid_statuses,

                "missing_codes": missing_codes,
            },
            status=status.HTTP_200_OK,
        )



class PublishAuditReportAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, public_audit_id):

        # Get role name from the related Role object
        role_name = (
            request.user.role.name.lower()
            if request.user.role
            else ""
        )

        # Only Admin can publish/unpublish
        if role_name != "admin":
            return Response(
                {
                    "detail": "Only Admin can publish or unpublish reports.",
                    "your_role": role_name,
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        published = request.data.get("published")

        if not isinstance(published, bool):
            return Response(
                {"detail": "'published' must be true or false."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        audit = Audit.objects.filter(
            public_audit_id=public_audit_id
        ).first()

        if not audit:
            return Response(
                {"detail": "Audit not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Find the report regardless of its current status
        report = AuditReport.objects.filter(
            audit=audit,
        ).first()

        if not report:
            return Response(
                {"detail": "Generated report not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Update publication status
        if published:
            report.status = "PUBLISHED"
            report.published = True
        else:
            report.status = "REPORT_GENERATED"
            report.published = False

        report.save(update_fields=["status", "published"])

        return Response(
            {
                "success": True,
                "message": (
                    "Report published."
                    if published
                    else "Report unpublished."
                ),
                "public_audit_id": public_audit_id,
                "report_status": report.status,
                "published": report.published,
            },
            status=status.HTTP_200_OK,
        )

class PublishedAuditReportsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user

        role_name = (
            user.role.name.lower()
            if user.role
            else ""
        )

        # Only Admin, Auditor, and Application Owner can access
        if role_name not in ["admin", "auditor", "auditee", "user"]:
            return Response(
                {"detail": "You do not have permission to view reports."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Base queryset: only published reports
        reports = AuditReport.objects.filter(
            published=True,
            status="PUBLISHED",
        ).select_related(
            "audit",
            "audit__application",
            "audit__auditor",
        )

        # Admin can view all published reports
        if role_name == "admin":
            auditor_id = request.query_params.get("auditor_id")
            application_id = request.query_params.get("application_id")

            if auditor_id:
                reports = reports.filter(
                    audit__auditor_id=auditor_id
                )

            if application_id:
                reports = reports.filter(
                    audit__application_id=application_id
                )

        # Auditor can view only reports for audits assigned to them
        elif role_name == "auditor":
            reports = reports.filter(
                audit__auditor=user
            )

            application_id = request.query_params.get("application_id")

            if application_id:
                reports = reports.filter(
                    audit__application_id=application_id
                )

        # Application Owner can view only their own applications' reports
        else:
            reports = reports.filter(
                audit__application__owner=user
            )

            application_id = request.query_params.get("application_id")

            if application_id:
                reports = reports.filter(
                    audit__application_id=application_id
                )

        reports = reports.order_by("-generated_at").distinct()

        data = []

        for report in reports:
            audit = report.audit
            application = audit.application

            auditor_name = ""

            if audit.auditor:
                auditor_name = (
                    f"{audit.auditor.first_name} "
                    f"{audit.auditor.last_name}"
                ).strip()

            data.append({
                "application_id": application.id,
                "application_name": application.name,
                "public_audit_id": audit.public_audit_id,
                "report_status": report.status,
                "published": report.published,
                "generated_at": report.generated_at,
                "auditor_id": audit.auditor_id,
                "auditor_name": auditor_name,
            })

        return Response(
            {
                "success": True,
                "count": len(data),
                "data": data,
            },
            status=status.HTTP_200_OK,
        )


# =========================================================
# SOURCE MODULE APIs
# =========================================================

class SourceModuleListCreateView(APIView):

    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request):

        modules = SourceModule.objects.all().order_by("name")
        serializer = SourceModuleSerializer(modules, many=True)

        return Response({
            "status": "success",
            "count": modules.count(),
            "data": serializer.data
        }, status=status.HTTP_200_OK)

    def post(self, request):

        serializer = SourceModuleSerializer(data=request.data)

        if serializer.is_valid():
            serializer.save()

            return Response({
                "status": "success",
                "message": "Source module created successfully",
                "data": serializer.data
            }, status=status.HTTP_201_CREATED)

        return Response({
            "status": "error",
            "errors": serializer.errors
        }, status=status.HTTP_400_BAD_REQUEST)


class SourceModuleDetailView(APIView):

    permission_classes = [IsAuthenticated, IsAdmin]

    def get_object(self, pk):
        return SourceModule.objects.filter(id=pk).first()

    def get(self, request, pk):

        module = self.get_object(pk)

        if not module:
            return Response({
                "status": "error",
                "message": "Source module not found"
            }, status=status.HTTP_404_NOT_FOUND)

        serializer = SourceModuleSerializer(module)

        return Response({
            "status": "success",
            "data": serializer.data
        }, status=status.HTTP_200_OK)

    def put(self, request, pk):
        return self.update_module(request, pk)

    def patch(self, request, pk):
        return self.update_module(request, pk)

    def update_module(self, request, pk):

        module = self.get_object(pk)

        if not module:
            return Response({
                "status": "error",
                "message": "Source module not found"
            }, status=status.HTTP_404_NOT_FOUND)

        serializer = SourceModuleSerializer(
            module,
            data=request.data,
            partial=True
        )

        if serializer.is_valid():
            serializer.save()

            return Response({
                "status": "success",
                "message": "Source module updated successfully",
                "data": serializer.data
            }, status=status.HTTP_200_OK)

        return Response({
            "status": "error",
            "errors": serializer.errors
        }, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):

        module = self.get_object(pk)

        if not module:
            return Response({
                "status": "error",
                "message": "Source module not found"
            }, status=status.HTTP_404_NOT_FOUND)

        if module.sub_checks.exists():
            return Response({
                "status": "error",
                "message": (
                    "This source module is assigned to sub-checks. "
                    "Deactivate it instead of deleting it."
                )
            }, status=status.HTTP_409_CONFLICT)

        module.delete()

        return Response({
            "status": "success",
            "message": "Source module deleted successfully"
        }, status=status.HTTP_200_OK)



# =========================================================
# SUB-CHECK APIs
# =========================================================



class SubCheckListCreateView(APIView):

    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request):

        sub_checks = SubCheck.objects.select_related(
            "checklist",
            "source_module"
        ).all()

        checklist = request.query_params.get("checklist")
        source_module = request.query_params.get("source_module")
        evaluation_mode = request.query_params.get("evaluation_mode")

        if checklist:
            sub_checks = sub_checks.filter(checklist_id=checklist)

        if source_module:
            sub_checks = sub_checks.filter(source_module_id=source_module)

        if evaluation_mode:
            sub_checks = sub_checks.filter(
                evaluation_mode=evaluation_mode.upper()
            )

        serializer = SubCheckSerializer(sub_checks, many=True)

        return Response({
            "status": "success",
            "count": len(serializer.data),
            "data": serializer.data
        }, status=status.HTTP_200_OK)

    def post(self, request):

        serializer = SubCheckSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        serializer.save()

        return Response({
            "status": "success",
            "message": "Sub-check created successfully",
            "data": serializer.data
        }, status=status.HTTP_201_CREATED)




class SubCheckDetailView(APIView):

    permission_classes = [IsAuthenticated, IsAdmin]

    def get_object(self, pk):

        return SubCheck.objects.select_related(
            "checklist",
            "source_module"
        ).filter(id=pk).first()

    def get(self, request, pk):

        sub_check = self.get_object(pk)

        if not sub_check:
            return Response({
                "status": "error",
                "message": "Sub-check not found"
            }, status=status.HTTP_404_NOT_FOUND)

        serializer = SubCheckSerializer(sub_check)

        return Response({
            "status": "success",
            "data": serializer.data
        }, status=status.HTTP_200_OK)

    def put(self, request, pk):
        return self.update_sub_check(request, pk)

    def patch(self, request, pk):
        return self.update_sub_check(request, pk)

    def update_sub_check(self, request, pk):

        sub_check = self.get_object(pk)

        if not sub_check:
            return Response({
                "status": "error",
                "message": "Sub-check not found"
            }, status=status.HTTP_404_NOT_FOUND)

        if sub_check.checklist.status != "draft":
            return Response({
                "status": "error",
                "message": "Only draft checklist sub-checks can be updated."
            }, status=status.HTTP_400_BAD_REQUEST)

        serializer = SubCheckSerializer(
            sub_check,
            data=request.data,
            partial=True
        )

        if not serializer.is_valid():
            return Response({
                "status": "error",
                "errors": serializer.errors
            }, status=status.HTTP_400_BAD_REQUEST)

        target_checklist = serializer.validated_data.get(
            "checklist",
            sub_check.checklist
        )

        if target_checklist.status != "draft":
            return Response({
                "status": "error",
                "message": "Sub-checks can only be assigned to draft checklists."
            }, status=status.HTTP_400_BAD_REQUEST)

        sub_check = serializer.save()

        return Response({
            "status": "success",
            "message": "Sub-check updated successfully",
            "data": SubCheckSerializer(sub_check).data
        }, status=status.HTTP_200_OK)

    def delete(self, request, pk):

        sub_check = self.get_object(pk)

        if not sub_check:
            return Response({
                "status": "error",
                "message": "Sub-check not found"
            }, status=status.HTTP_404_NOT_FOUND)

        if sub_check.checklist.status != "draft":
            return Response({
                "status": "error",
                "message": "Only draft checklist sub-checks can be deleted."
            }, status=status.HTTP_400_BAD_REQUEST)

        sub_check.delete()

        return Response({
            "status": "success",
            "message": "Sub-check deleted successfully"
        }, status=status.HTTP_200_OK)