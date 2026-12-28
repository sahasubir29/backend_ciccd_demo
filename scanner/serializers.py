from rest_framework import serializers

from .models import (
    ScanJob,
    ScanFinding
)


class ScanJobSerializer(
    serializers.ModelSerializer
):

    class Meta:

        model = ScanJob

        fields = '__all__'


class ScanFindingSerializer(
    serializers.ModelSerializer
):

    class Meta:

        model = ScanFinding

        fields = '__all__'