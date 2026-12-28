from celery import shared_task

from django.utils import timezone

from scanner.models import (
    ScanJob,
    ScanFinding
)
import json
from scanner.services.scan_executor import (
    execute_scan
)
from scanner.security.ssrf import validate_scan_url

VALID_SEVERITIES = [
    "INFO",
    "LOW",
    "MEDIUM",
    "HIGH",
    "CRITICAL"
]


def get_dpdp_reference(issue):
    return (
        issue.get("dpdp_reference")
        or issue.get("dpdpReference")
        or issue.get("reference")
        or issue.get("clause")
    )


def resolve_evidence_mapping(job, issue):
    from checklists.models import Evidence, ChecklistEvidence

    dpdp_reference = get_dpdp_reference(issue)

    evidence = Evidence.objects.filter(
        scanner=job.scanner,
        field_type="scanner_result",
        is_active=True
    ).first()

    checklist_evidence = None

    if evidence and dpdp_reference:
        checklist_evidence = ChecklistEvidence.objects.filter(
            evidence=evidence,
            dpdp_reference=dpdp_reference
        ).first()

    if evidence and not checklist_evidence:
        checklist_evidence = ChecklistEvidence.objects.filter(
            evidence=evidence,
            is_required=True
        ).first()

    return evidence, checklist_evidence, dpdp_reference


@shared_task
def process_scan_job(job_id, scanner_options=None):

    try:
        job = ScanJob.objects.get(
            id=job_id
        )

    except ScanJob.DoesNotExist:
        return

    try:
        # =====================================
        # UPDATE JOB STATUS
        # =====================================

        job.status = "RUNNING"
        job.started_at = timezone.now()
        job.error_message = None
        job.save()

        # =====================================
        # EXECUTE SCANNER
        # =====================================

        scanner_key = job.scanner.scanner_key

        # Revalidate immediately before the worker connects.
        safe_target = validate_scan_url(job.url)

        result = execute_scan(
            scanner_key,
            safe_target,
            scanner_options or {},
        )
        print("\n========== CELERY SCAN RESULT ==========", flush=True)
        print(json.dumps(result, indent=2, default=str), flush=True)
        print("========================================\n", flush=True)

        # =====================================
        # STORE RAW RESULT
        # =====================================

        job.result = result

        # =====================================
        # REMOVE OLD FINDINGS
        # =====================================

        job.findings.all().delete()

        # =====================================
        # EXTRACT ISSUES
        # =====================================

        issues = result.get(
            "issues",
            []
        )

        # =====================================
        # CREATE FINDINGS
        # =====================================

        for issue in issues:

            severity = issue.get(
                "severity",
                "LOW"
            ).upper()

            if severity not in VALID_SEVERITIES:
                severity = "LOW"

            evidence, checklist_evidence, dpdp_reference = resolve_evidence_mapping(
                job,
                issue
            )

            ScanFinding.objects.create(
                scan_job=job,

                evidence=evidence,
                checklist_evidence=checklist_evidence,

                finding_type=issue.get(
                    "finding_type",
                    scanner_key
                ),

                severity=severity,

                dpdp_reference=dpdp_reference,

                title=issue.get(
                    "title",
                    "Issue"
                ),

                description=(
                    issue.get("description")
                    or issue.get("recommendation")
                    or ""
                ),

                metadata=issue
            )

        # =====================================
        # MARK COMPLETED
        # =====================================

        job.status = "COMPLETED"

    except Exception as e:
        # =====================================
        # HANDLE FAILURE
        # =====================================
        print("\n========== CELERY SCAN ERROR ==========", flush=True)
        print(str(e), flush=True)
        print("=======================================\n", flush=True)
        job.status = "FAILED"
        job.error_message = str(e)

    finally:
        # =====================================
        # COMPLETE TIMESTAMP
        # =====================================

        job.completed_at = timezone.now()
        job.save()