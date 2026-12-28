from django.urls import path
from .views import ApplicationTypeCreateView,ApplicationTypeListView,ApplicationCreateView,ApplicationListAPIView, ApplicationAssignUpdateView,PendingApplicationListAPIView,ApprovedApplicationListAPIView
from .views import RejectedApplicationListAPIView,ApplicationUpdateAPIView,ApplicationStatusUpdateAPIView,ApplicationDetailAPIView,PublicAuditDetailsAPIView
urlpatterns = [
    #type of applications
    path('types/create/', ApplicationTypeCreateView.as_view()),
    path('types/', ApplicationTypeListView.as_view()),
    #for applications
    path('create/', ApplicationCreateView.as_view()),
    path('applications/', ApplicationListAPIView.as_view(), name='application-list'),
    path('admin/application/<int:app_id>/assign/', ApplicationAssignUpdateView.as_view()),
    path('applications/pending/',PendingApplicationListAPIView.as_view(),name='pending-application-list'),
    path('applications/approved/',ApprovedApplicationListAPIView.as_view(),name='approved-application-list'),
    path('applications/rejected/',RejectedApplicationListAPIView.as_view(),name='rejected-application-list'),
    path('applications/<int:pk>/update/',ApplicationUpdateAPIView.as_view(),name='application-update'),
    path('applications/<int:pk>/status/',ApplicationStatusUpdateAPIView.as_view(),name='application-status-update'),
    path('applications/<int:application_id>/',ApplicationDetailAPIView.as_view(),name='application-detail'),
    path(
    '<str:public_audit_id>/',
    PublicAuditDetailsAPIView.as_view(),
    name='public-audit-details'
),
]