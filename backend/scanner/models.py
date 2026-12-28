from django.db import models

from audits.models import Audit



class Scanner(models.Model):

    name = models.CharField(
        max_length=100
    )

    scanner_key = models.CharField(
        max_length=100,
        unique=True
    )

    description = models.TextField(
        blank=True,
        null=True
    )

    is_active = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    def __str__(self):

        return self.name

class ScanJob(models.Model):

    STATUS_CHOICES = (
        ('PENDING', 'Pending'),
        ('RUNNING', 'Running'),
        ('COMPLETED', 'Completed'),
        ('FAILED', 'Failed'),
    )

    scanner = models.ForeignKey(
        Scanner,
        on_delete=models.CASCADE,
        related_name='scan_jobs'
    )

    audit = models.ForeignKey(
        Audit,
        on_delete=models.CASCADE,
        related_name='scan_jobs'
    )

    url = models.URLField(
        max_length=500
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='PENDING'
    )

    started_at = models.DateTimeField(
        null=True,
        blank=True
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    result = models.JSONField(
        null=True,
        blank=True
    )

    error_message = models.TextField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )


class ScanFinding(models.Model):

    SEVERITY_CHOICES = (
        ('INFO', 'Info'),
        ('LOW', 'Low'),
        ('MEDIUM', 'Medium'),
        ('HIGH', 'High'),
        ('CRITICAL', 'Critical'),
    )

    STATUS_CHOICES = (
        ('OPEN', 'Open'),
        ('FIXED', 'Fixed'),
        ('FALSE_POSITIVE', 'False Positive'),
    )

    scan_job = models.ForeignKey(
        ScanJob,
        on_delete=models.CASCADE,
        related_name='findings'
    )

    evidence = models.ForeignKey(
        "checklists.Evidence",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="scan_findings"
    )

    checklist_evidence = models.ForeignKey(
        "checklists.ChecklistEvidence",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="scan_findings"
    )

    finding_type = models.CharField(
        max_length=100
    )

    severity = models.CharField(
        max_length=20,
        choices=SEVERITY_CHOICES
    )

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default='OPEN'
    )

    dpdp_reference = models.CharField(
        max_length=100,
        null=True,
        blank=True
    )

    title = models.CharField(
        max_length=255
    )

    description = models.TextField()

    metadata = models.JSONField(
        null=True,
        blank=True
    )

    evidence_file = models.FileField(
        upload_to='scan_evidence/',
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title