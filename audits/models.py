from django.db.models import Max
from django.db import models
from django.db.models import Max

from applications.models import Application
from users.models import User


class Audit(models.Model):
    class Status(models.TextChoices):
        PENDING_ACCEPTANCE = (
            "pending_acceptance",
            "Pending Auditor Acceptance",
        )
        ASSIGNED = "assigned", "Assigned"
        DECLINED = "declined", "Declined by Auditor"
        IN_PROGRESS = "in_progress", "In Progress"
        AUDIT_COMPLETED = "audit_completed", "Audit Completed"
        REPORT_GENERATED = "report_generated", "Report Generated"
        UNDER_REVIEW = "under_review", "Under Review"
        ONGOING_REVIEW = "ongoing_review", "Ongoing Review"
        REVIEW_COMPLETED = "review_completed", "Review Completed"
        FAILED = "failed", "Failed"
        COMPLETED = "COMPLETED", "Completed"

    # ---------------------------------------------------------
    # Public audit identifier
    #
    # Example:
    # DPA-2026-000001
    # DPA-2026-000002
    # DPA-2026-000003
    #
    # Django's default numeric "id" remains unchanged and
    # continues to be used internally for database relations.
    # ---------------------------------------------------------
    public_audit_id = models.CharField(
        max_length=30,
        unique=True,
        editable=False,
        null=True,
        blank=True,
    )

    application = models.ForeignKey(
        Application,
        on_delete=models.CASCADE,
        related_name="audits",
    )

    auditor = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="audits",
    )

    reviewer = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviews",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING_ACCEPTANCE,
    )

    remarks = models.TextField(
        blank=True,
        null=True,
    )

    audit_completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    audit_deadline = models.DateField(
        null=True,
        blank=True,
    )

    assignment_responded_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    assignment_rejection_reason = models.TextField(
        null=True,
        blank=True,
    )

    assigned_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name="assigned_audits",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["application"],
                condition=~models.Q(
                    status__in=[
                        "failed",
                        "declined",
                    ]
                ),
                name="unique_active_audit_per_application",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.public_audit_id:
            current_year = self.created_at.year if self.created_at else None

            if not current_year:
                from django.utils import timezone
                current_year = timezone.now().year

            prefix = f"DPA-{current_year}-"

            last_audit = (
                Audit.objects
                .filter(public_audit_id__startswith=prefix)
                .order_by("-public_audit_id")
                .first()
            )

            if last_audit and last_audit.public_audit_id:
                try:
                    last_number = int(
                        last_audit.public_audit_id.split("-")[-1]
                    )
                except (ValueError, IndexError):
                    last_number = 0
            else:
                last_number = 0

            self.public_audit_id = (
                f"{prefix}{last_number + 1:06d}"
            )

        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.application.name} - "
            f"{self.auditor.username}"
        )


class AuditorSubCheckResponse(models.Model):

    STATUS_CHOICES = [
        ("COMPLIANCE", "COMPLIANCE"),
        ("NON_COMPLIANCE", "NON_COMPLIANCE"),
        ("PARTIAL", "PARTIAL"),
        ("REVIEW", "REVIEW"),
        ("NOT_EVALUATED", "NOT_EVALUATED"),
        ("NOT_APPLICABLE", "NOT_APPLICABLE"),
    ]

    audit = models.ForeignKey(
        Audit,
        on_delete=models.CASCADE,
        related_name="auditor_subcheck_responses",
    )

    sub_check = models.ForeignKey(
    "checklists.SubCheck",
    on_delete=models.PROTECT,
    related_name="auditor_responses",
    )

    auditor = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="auditor_subcheck_responses",
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
    )

    comment = models.TextField(
        blank=True,
        null=True,
    )

    evidence = models.FileField(
        upload_to="auditor_subcheck_evidence/",
        blank=True,
        null=True,
        max_length=500,
    )

    consent_evidence = models.JSONField(
        default=list,
        blank=True,
    )

    breach_evidence = models.JSONField(
    default=dict,
    blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["audit", "sub_check"],
                name="unique_auditor_response_per_audit_subcheck",
            ),
        ]

    def __str__(self):
        return (
            f"{self.audit.public_audit_id} - "
            f"{self.sub_check.code} - "
            f"{self.status}"
        )