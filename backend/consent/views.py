from rest_framework.views import APIView
from rest_framework.response import Response

from .models import ConsentScan
from .tasks import run_consent_scan


class ConsentScanAPIView(APIView):

    def post(self, request):

        url = request.data.get("url")

        scan = ConsentScan.objects.create(
            url=url
        )

        run_consent_scan.delay(scan.id)

        return Response({
            "job_id": scan.id,
            "status": scan.status
        })


class ConsentScanDetailAPIView(APIView):

    def get(self, request, scan_id):

        scan = ConsentScan.objects.get(
            id=scan_id
        )

        return Response({
            "job_id": scan.id,
            "url": scan.url,
            "status": scan.status,
            "result": getattr(scan, "result", None),
            "created_at": scan.created_at,
        })