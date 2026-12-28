from rest_framework import serializers

from .models import Application, ApplicationType


class ApplicationTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ApplicationType
        fields = [
            "id",
            "name",
        ]


class ApplicationSerializer(serializers.ModelSerializer):
    type_name = serializers.CharField(
        source="type.name",
        read_only=True,
    )

    class Meta:
        model = Application

        fields = [
            "id",
            "name",
            "description",
            "type",
            "type_name",
            "environment",
            "owner",
            "status",
            "auditor",
            "department",
            "url",
            "version",
            "data_categories",
            "created_at",
            "remarks",
        ]

        read_only_fields = [
            "id",
            "type_name",
            "owner",
            "status",
            "auditor",
            "remarks",
            "created_at",
        ]