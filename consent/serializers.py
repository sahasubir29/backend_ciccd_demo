from rest_framework import serializers

from .models import ConsentScan


class ConsentScanCreateSerializer(serializers.Serializer):
    url = serializers.URLField()


class ConsentScanSerializer(serializers.ModelSerializer):

    class Meta:
        model = ConsentScan
        fields = [
            "id",
            "url",
            "status",
            "result",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "status",
            "result",
            "created_at",
        ]