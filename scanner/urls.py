from django.urls import path

from .views import (
    CreateScanView,
    ScanStatusView,
    ScannerListView,
    DataBreachAuditListAPIView,
    StartDataBreachScanAPIView,
    DataBreachScanResultsAPIView,
    ConsentAuditListAPIView
)

urlpatterns = [
    path(
    "consent/audits/",
    ConsentAuditListAPIView.as_view(),
    name="consent-audits",
    ),
    path(
    "data-breach/<int:audit_id>/results/",
    DataBreachScanResultsAPIView.as_view(),
    name="data-breach-scan-results",
    ),
    path(
    "data-breach/audits/",
    DataBreachAuditListAPIView.as_view(),
    name="data-breach-audits",
    ),

    path(
        "data-breach/<int:audit_id>/scan/",
        StartDataBreachScanAPIView.as_view(),
        name="start-data-breach-scan",
    ),

    path(
        'webscan/',
        CreateScanView.as_view()
    ),

    path(
        'webscan/<int:job_id>/',
        ScanStatusView.as_view()
    ),
    path(
        "scanners/",
        ScannerListView.as_view(),
        name="scanner-list"
    ),
    path(
    "consent/audits/",
    ConsentAuditListAPIView.as_view(),
    name="consent-audits",
    ),
]