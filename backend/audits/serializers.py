from django.utils import timezone
from rest_framework import serializers

from .models import Audit


class AuditSerializer(serializers.ModelSerializer):
    audit_id = serializers.IntegerField(
        source="id",
        read_only=True,
    )

    application_id = serializers.IntegerField(
        read_only=True,
    )

    application_name = serializers.CharField(
        source="application.name",
        read_only=True,
    )

    auditor_id = serializers.IntegerField(
        read_only=True,
    )

    auditor_name = serializers.CharField(
        source="auditor.username",
        read_only=True,
    )

    assigned_by_id = serializers.IntegerField(
        read_only=True,
    )

    assigned_by_name = serializers.SerializerMethodField()
    remaining_days = serializers.SerializerMethodField()

    class Meta:
        model = Audit

        fields = [
            "audit_id",
            "application_id",
            "application_name",
            "auditor_id",
            "auditor_name",
            "assigned_by_id",
            "assigned_by_name",
            "status",
            "remarks",
            "created_at",
            "updated_at",
            "audit_deadline",
            "remaining_days",
            "assignment_responded_at",
            "assignment_rejection_reason",
            "public_audit_id"
        ]

        read_only_fields = [
            "status",
            "remarks",
            "created_at",
            "updated_at",
            "assignment_responded_at",
            "assignment_rejection_reason",
        ]

    def get_remaining_days(self, obj):
        if not obj.audit_deadline:
            return None

        today = timezone.localdate()
        return (obj.audit_deadline - today).days

    def get_assigned_by_name(self, obj):
        if obj.assigned_by:
            return obj.assigned_by.username

        return None