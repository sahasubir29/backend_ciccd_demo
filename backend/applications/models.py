from django.db import models
from users.models import User


class ApplicationType(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def _str_(self):
        return self.name


class Application(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"

        PENDING_ACCEPTANCE = (
            "pending_acceptance",
            "Pending Auditor Acceptance",
        )

        AUDITOR_DECLINED = (
            "auditor_declined",
            "Auditor Declined",
        )

        ASSIGNED = "assigned", "Assigned"
        REJECTED = "rejected", "Rejected"
        RESUBMITTED = "resubmitted", "Resubmitted"
        IN_PROGRESS = "in_progress", "In Progress"
        AUDIT_COMPLETED = "audit_completed", "Audit Completed"
        REPORT_GENERATED = "report_generated", "Report Generated"
        UNDER_REVIEW = "under_review", "Under Review"
        ONGOING_REVIEW = "ongoing_review", "Ongoing Review"
        REVIEW_COMPLETED = "review_completed", "Review Completed"
        FAILED = "failed", "Failed"
        
        
    name = models.CharField(max_length=255)
    description = models.TextField()

    type = models.ForeignKey(ApplicationType, on_delete=models.SET_NULL, null=True)

    environment = models.CharField(max_length=100)

    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    
    status = models.CharField(
    max_length=20,
    choices=Status.choices,
    default=Status.PENDING,
    )

   
    auditor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_applications'
    )
    department = models.CharField(max_length=255, blank=True)
    url = models.URLField(blank=True)
    version = models.CharField(max_length=50, blank=True)

    data_categories = models.TextField(
        blank=True,
        null=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    remarks = models.TextField(blank=True, null=True)

    # Web Application
    authentication_required = models.BooleanField(default=False)
    web_username = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )
    web_password = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )

    # Database
    database_name = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )
    database_type = models.CharField(
        max_length=50,
        blank=True,
        null=True
    )
    database_host = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )
    database_port = models.CharField(
        max_length=20,
        blank=True,
        null=True
    )
    database_username = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )
    database_password = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )

    def _str_(self):
        return self.name