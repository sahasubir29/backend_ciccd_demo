from django.db import models

from applications.models import ApplicationType
from applications.models import Application
from scanner.models import Scanner
from users.models import User
from audits.models import Audit


# ----------------------------- DYNAMIC CHECKLIST MODULE ----------------------------------


class ChecklistRequest(models.Model):

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('under_review', 'Under Review'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ]

    application = models.ForeignKey(
        Application,
        on_delete=models.CASCADE,
        related_name='checklist_requests'
    )

    requested_by = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='checklist_requests'
    )

    title = models.CharField(max_length=255)
    description = models.TextField()

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='pending'
    )

    promote_to_master = models.BooleanField(default=False)

    assigned_reviewer = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='assigned_checklist_reviews'
    )

    reviewed_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='completed_checklist_reviews'
    )

    reviewed_at = models.DateTimeField(null=True, blank=True)

    remarks = models.TextField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.title} - {self.application.name}"


class ChecklistDomain(models.Model):
    code = models.CharField(
            max_length=150,
            unique=True,
            blank=True,
            null=True
        )
    name = models.CharField(
        max_length=150,
        unique=True
    )

    description = models.TextField(
        blank=True
    )

    is_active = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["name"]

    tools = models.ManyToManyField(
        "Tool",
        blank=True,
        related_name="domains"
    )

    def __str__(self):
        return self.name


class ChecklistItem(models.Model):

    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("published", "Published"),
        ("deprecated", "Deprecated"),
    ]

    domain = models.ForeignKey(
        ChecklistDomain,
        on_delete=models.PROTECT,
        related_name="checklists"
    )

    code = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        help_text="Checklist identifier from the source Excel, e.g. A1, A2."
    )

    clause = models.CharField(
        max_length=255
    )

    description = models.TextField()

    version = models.CharField(
        max_length=20,
        default="1.0"
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="draft"
    )

    application_types = models.ManyToManyField(
        ApplicationType,
        related_name="checklists",
        blank=True,
    )

    published_at = models.DateTimeField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        unique_together = (
            "domain",
            "code",
            "version"
        )

    remedial_suggestion = models.TextField(
    blank=True,
    null=True,
    help_text="Recommended corrective action for this checklist item."
    )

    def __str__(self):
        return f"{self.clause} - v{self.version}"


class Evidence(models.Model):

    COLLECTION_CHOICES = [
        ("manual", "Manual"),
        ("automated", "Automated"),
        ("hybrid", "Hybrid"),
    ]

    FIELD_TYPES = [
        ("text", "Text"),
        ("textarea", "Textarea"),
        ("select", "Select"),
        ("checkbox", "Checkbox"),
        ("date", "Date"),
        ("number", "Number"),
        ("file", "File"),
        ("scanner_result", "Scanner Result"),
    ]

    DATA_PROVIDER_CHOICES = [
        ("auditor", "Auditor"),
        ("auditee", "Auditee"),
        ("system", "System"),
    ]

    name = models.CharField(max_length=255)

    description = models.TextField(blank=True)

    collection_type = models.CharField(
        max_length=20,
        choices=COLLECTION_CHOICES,
        default="manual"
    )

    data_provider = models.CharField(
        max_length=20,
        choices=DATA_PROVIDER_CHOICES,
        default="auditee"
    )

    field_type = models.CharField(
        max_length=30,
        choices=FIELD_TYPES,
        default="textarea"
    )

    scanner = models.ForeignKey(
        Scanner,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="evidence_items"
    )

    options = models.JSONField(
        null=True,
        blank=True
    )

    is_active = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ChecklistEvidence(models.Model):

    SEVERITY_CHOICES = [
        ("low", "Low"),
        ("medium", "Medium"),
        ("high", "High"),
        ("critical", "Critical"),
    ]

    checklist = models.ForeignKey(
        ChecklistItem,
        on_delete=models.CASCADE,
        related_name="evidence_mappings"
    )

    evidence = models.ForeignKey(
        Evidence,
        on_delete=models.PROTECT,
        related_name="checklist_mappings"
    )

    severity = models.CharField(
        max_length=20,
        choices=SEVERITY_CHOICES,
        default="medium"
    )

    is_required = models.BooleanField(
        default=True
    )

    order = models.PositiveIntegerField(
        default=0
    )

    guidance = models.TextField(
        blank=True
    )

    dpdp_reference = models.CharField(
        max_length=100,
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["order", "id"]

        unique_together = (
            "checklist",
            "evidence"
        )

    def __str__(self):
        return f"{self.checklist} - {self.evidence}"


Checklist = ChecklistItem


# ----------------------------- AI CHECKLIST RESULT ----------------------------------


class AuditChecklistResult(models.Model):

    RESULT_CHOICES = [
        ("PASS", "PASS"),
        ("FAIL", "FAIL"),
        ("PARTIAL_COMPLIANCE", "PARTIAL_COMPLIANCE"),
        ("NOT_EVALUATED", "NOT_EVALUATED"),
        ("NOT_APPLICABLE", "NOT_APPLICABLE"),
    ]

    # ------------------------------------------------------------------
    # AUDIT
    # ------------------------------------------------------------------

    audit = models.ForeignKey(
        Audit,
        on_delete=models.CASCADE,
        related_name="checklist_results"
    )

    # ------------------------------------------------------------------
    # CHECKLIST
    # ------------------------------------------------------------------

    checklist = models.ForeignKey(
        ChecklistItem,
        on_delete=models.PROTECT,
        related_name="audit_results"
    )

    # ------------------------------------------------------------------
    # AI EVALUATION
    # ------------------------------------------------------------------

    ai_value = models.CharField(
        max_length=30,
        choices=RESULT_CHOICES
    )

    ai_confidence = models.FloatField(
        null=True,
        blank=True
    )

    ai_reason = models.TextField(
        blank=True
    )

    ai_evidence = models.JSONField(
        default=list,
        blank=True
    )

    requires_manual_review = models.BooleanField(
        default=False
    )

    # ------------------------------------------------------------------
    # AUDITOR OVERRIDE
    # ------------------------------------------------------------------

    auditor_value = models.CharField(
        max_length=30,
        choices=RESULT_CHOICES,
        null=True,
        blank=True
    )

    auditor_remark = models.TextField(
        null=True,
        blank=True
    )

    # ------------------------------------------------------------------
    # FINAL RESULT
    # ------------------------------------------------------------------

    final_value = models.CharField(
        max_length=30,
        choices=RESULT_CHOICES,
        null=True,
        blank=True
    )

    finalized_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="finalized_checklist_results"
    )

    finalized_at = models.DateTimeField(
        null=True,
        blank=True
    )

    # ------------------------------------------------------------------
    # TIMESTAMPS
    # ------------------------------------------------------------------

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        unique_together = (
            "audit",
            "checklist",
        )

    def __str__(self):
        return f"{self.audit.public_audit_id} - {self.checklist.clause}"


class AIEvaluationJob(models.Model):

    STATUS_CHOICES = [
        ("QUEUED", "QUEUED"),
        ("RUNNING", "RUNNING"),
        ("COMPLETED", "COMPLETED"),
        ("FAILED", "FAILED"),
    ]

    audit = models.OneToOneField(
        Audit,
        on_delete=models.CASCADE,
        related_name="ai_evaluation_job",
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="QUEUED",
    )

    error_message = models.TextField(
        null=True,
        blank=True,
    )

    results_count = models.PositiveIntegerField(
        default=0,
    )

    started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return (
            f"{self.audit.public_audit_id} - "
            f"{self.status}"
        )


class AutomatedChecklistResult(models.Model):

    audit = models.ForeignKey(
        Audit,
        on_delete=models.CASCADE,
        related_name="automated_checklist_results",
    )

    checklist = models.ForeignKey(
        ChecklistItem,
        on_delete=models.PROTECT,
        related_name="automated_results",
    )

    value = models.CharField(
        max_length=30,
        choices=[
            ("PASS", "PASS"),
            ("FAIL", "FAIL"),
            ("PARTIAL_COMPLIANCE", "PARTIAL_COMPLIANCE"),
            ("NOT_EVALUATED", "NOT_EVALUATED"),
            ("NOT_APPLICABLE", "NOT_APPLICABLE"),
        ],
    )

    confidence = models.FloatField(
        null=True,
        blank=True,
    )

    reason = models.TextField(
        blank=True,
    )

    evidence = models.JSONField(
        default=list,
        blank=True,
    )

    rule_name = models.CharField(
        max_length=100,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        unique_together = (
            "audit",
            "checklist",
        )



class AuditReport(models.Model):

    STATUS_CHOICES = [
        ("GENERATING", "Generating"),
        ("REPORT_GENERATED", "Report Generated"),
        ("FAILED", "Failed"),
    ]

    audit = models.OneToOneField(
        Audit,
        on_delete=models.CASCADE,
        related_name="generated_report",
    )

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="GENERATING",
    )
    published = models.BooleanField(default=False)

    # Stores the complete JSON response used to build the report
    report_data = models.JSONField(
        null=True,
        blank=True,
    )

    # Stores the final rendered HTML
    rendered_html = models.TextField(
        blank=True,
    )

    error_message = models.TextField(
        blank=True,
    )

    generated_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return f"{self.audit.public_audit_id} - {self.status}"



class Tool(models.Model):
    name = models.CharField(
        max_length=150,
        unique=True
    )

    tool_url = models.URLField(
        max_length=500
    )

    description = models.TextField(
        blank=True
    )

    is_active = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class AuditorChecklistResponse(models.Model):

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
        related_name="auditor_checklist_responses",
    )

    domain = models.ForeignKey(
        ChecklistDomain,
        on_delete=models.PROTECT,
        related_name="auditor_checklist_responses",
    )

    checklist = models.ForeignKey(
        ChecklistItem,
        on_delete=models.PROTECT,
        related_name="auditor_responses",
    )

    auditor = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="auditor_checklist_responses",
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
    )

    evidence = models.FileField(
        upload_to="auditor_checklist_evidence/",
        blank=True,
        null=True,
        max_length=500,
    )
    consent_evidence = models.JSONField(
    default=list,
    blank=True,
    )

    comment = models.TextField(
        blank=True,
        null=True,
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
                fields=["audit", "checklist"],
                name="unique_auditor_response_per_audit_checklist",
            ),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.checklist_id and self.domain_id:
            if self.checklist.domain_id != self.domain_id:
                raise ValidationError(
                    "The selected domain must match the checklist item's domain."
                )

    def __str__(self):
        return (
            f"{self.audit.public_audit_id} - "
            f"{self.domain.name} - "
            f"{self.checklist.clause} - "
            f"{self.status}"
        )



class SourceModule(models.Model):

    name = models.CharField(
        max_length=100,
        unique=True
    )

    code = models.CharField(
        max_length=30,
        unique=True
    )

    description = models.TextField(
        blank=True
    )

    is_active = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name






class SubCheck(models.Model):

    EVALUATION_MODE_CHOICES = [
        ("AUTOMATED", "Automated"),
        ("MANUAL", "Manual"),
        ("HYBRID", "Hybrid"),
    ]

    checklist = models.ForeignKey(
        ChecklistItem,
        on_delete=models.CASCADE,
        related_name="sub_checks"
    )

    source_module = models.ForeignKey(
        SourceModule,
        on_delete=models.PROTECT,
        related_name="sub_checks",
        null=True,
        blank=True
    )

    name = models.CharField(max_length=255)

    evaluation_mode = models.CharField(
        max_length=20,
        choices=EVALUATION_MODE_CHOICES,
        default="AUTOMATED"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)
    response_mapping = models.JSONField(
    null=True,
    blank=True
    )

    def __str__(self):
        return self.name



