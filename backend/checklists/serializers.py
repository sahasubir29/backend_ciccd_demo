from rest_framework import serializers

from .models import (
    ChecklistDomain,
    ChecklistItem,
    Evidence,
    ChecklistEvidence,
    ChecklistRequest,
    SourceModule,
    SubCheck,
)

#------------------------DYNAMIC CHECKLISTS------------------------
class ChecklistRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChecklistRequest
        fields = '__all__'
        read_only_fields = (
            'status',
            'requested_by',
            'assigned_reviewer',
            'reviewed_by',
            'reviewed_at',
        )
class SourceModuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = SourceModule
        fields = "__all__"
        read_only_fields = ("id", "created_at", "updated_at")



class SubCheckSerializer(serializers.ModelSerializer):

    class Meta:
        model = SubCheck
        fields = "__all__"
        read_only_fields = ("id", "created_at", "updated_at")
        extra_kwargs = {
            "source_module": {
                "required": False,
                "allow_null": True
            }
        }


class ChecklistDomainSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChecklistDomain
        fields = "__all__"


class ChecklistItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChecklistItem
        fields = "__all__"


class EvidenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Evidence
        fields = "__all__"

    def validate(self, attrs):
        collection_type = attrs.get(
            "collection_type",
            getattr(self.instance, "collection_type", "manual")
        )

        field_type = attrs.get(
            "field_type",
            getattr(self.instance, "field_type", "textarea")
        )

        scanner = attrs.get(
            "scanner",
            getattr(self.instance, "scanner", None)
        )

        if field_type == "scanner_result" and collection_type not in ["automated", "hybrid"]:
            raise serializers.ValidationError(
                {
                    "field_type": "scanner_result is only allowed for automated or hybrid evidence."
                }
            )

        if collection_type == "automated" and field_type != "scanner_result":
            raise serializers.ValidationError(
                {
                    "field_type": "Automated evidence must use scanner_result field type."
                }
            )

        if field_type == "scanner_result" and not scanner:
            raise serializers.ValidationError(
                {
                    "scanner": "Scanner is required for scanner_result evidence."
                }
            )

        if field_type != "scanner_result" and scanner:
            raise serializers.ValidationError(
                {
                    "scanner": "Scanner is only allowed when field_type is scanner_result."
                }
            )

        return attrs

    def update(self, instance, validated_data):
        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        if instance.field_type != "scanner_result":
            instance.scanner = None

        instance.save()
        return instance


class ChecklistEvidenceReadSerializer(serializers.ModelSerializer):
    evidence = EvidenceSerializer(read_only=True)

    class Meta:
        model = ChecklistEvidence
        fields = [
            "id",
            "evidence",
            "severity",
            "is_required",
            "order",
            "guidance",
            "dpdp_reference",
        ]


class ChecklistItemReadSerializer(serializers.ModelSerializer):
    sub_checks = SubCheckSerializer(many=True, read_only=True)

    class Meta:
        model = ChecklistItem
        fields = [
            "id",
            "domain",
            "clause",
            "description",
            "version",
            "status",
            "application_types",
            "published_at",
            "created_at",
            "updated_at",
            "sub_checks",
        ]


class ChecklistEvidenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChecklistEvidence
        fields = "__all__"




from .models import AuditorChecklistResponse


class AuditorChecklistResponseSerializer(serializers.ModelSerializer):
    domain_name = serializers.CharField(
        source="domain.name",
        read_only=True,
    )

    checklist_text = serializers.CharField(
        source="checklist.clause",
        read_only=True,
    )

    auditor_name = serializers.CharField(
        source="auditor.username",
        read_only=True,
    )

    class Meta:
        model = AuditorChecklistResponse
        fields = [
            "id",
            "audit",
            "domain",
            "domain_name",
            "checklist",
            "checklist_text",
            "auditor",
            "auditor_name",
            "status",
            "evidence",
            "comment",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "audit",
            "domain",
            "domain_name",
            "checklist_text",
            "auditor",
            "auditor_name",
            "created_at",
            "updated_at",
        ]