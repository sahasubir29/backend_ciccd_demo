from django.urls import path
from .views import ConsentScanAPIView,ConsentScanDetailAPIView

urlpatterns = [
    path(
        "scan/",
        ConsentScanAPIView.as_view(),
        name="consent-scan"
    ),
    path(
    "scan/<int:scan_id>/",
    ConsentScanDetailAPIView.as_view(),
)
]