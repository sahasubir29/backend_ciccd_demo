
from django.db.models import F, OuterRef, Q, Subquery

from applications.models import Application
from audits.models import Audit
from checklists.models import AuditReport
from scanner.models import ScanJob


# ============================================================
# APPLICATION WORKFLOW STATUSES
# ============================================================

IN_PROGRESS_STATUSES = [
    "pending",
    "approved",
    "pending_acceptance",
    "assigned",
    "resubmitted",
    "in_progress",
    "under_review",
    "ongoing_review",
]

COMPLETED_APPLICATION_STATUSES = [
    "audit_completed",
    "report_generated",
    "review_completed",
]

UNSUCCESSFUL_APPLICATION_STATUSES = [
    "rejected",
    "auditor_declined",
    "failed",
]


# ============================================================
# AUDIT WORKFLOW STATUSES
# ============================================================

IN_PROGRESS_AUDIT_STATUSES = [
    "pending_acceptance",
    "assigned",
    "in_progress",
    "under_review",
    "ongoing_review",
]

COMPLETED_AUDIT_STATUSES = [
    "audit_completed",
    "report_generated",
    "review_completed",
    "COMPLETED",
]

UNSUCCESSFUL_AUDIT_STATUSES = [
    "declined",
    "failed",
]


# ============================================================
# ROLE MANAGEMENT
# ============================================================

def get_role_name(user):

    role = getattr(user, "role", None)

    return (
        (getattr(role, "name", "") or "")
        .strip()
        .lower()
        if role else ""
    )


# ============================================================
# ROLE-BASED QUERYSETS
# ============================================================

def get_dashboard_querysets(user):

    role = get_role_name(user)

    # ADMIN / SUPERADMIN
    if role in ("admin", "superadmin"):

        applications = Application.objects.all()

        audits = Audit.objects.all()

        scan_jobs = ScanJob.objects.all()

    # AUDITOR
    elif role == "auditor":

        audits = Audit.objects.filter(
            Q(auditor=user) |
            Q(reviewer=user)
        ).distinct()

        applications = Application.objects.filter(
            Q(auditor=user) |
            Q(audits__in=audits)
        ).distinct()

        scan_jobs = ScanJob.objects.filter(
            audit__in=audits
        ).distinct()

    # AUDITEE / USER
    elif role in ("user", "auditee"):

        applications = Application.objects.filter(
            owner=user
        )

        audits = Audit.objects.filter(
            application__owner=user
        )

        scan_jobs = ScanJob.objects.filter(
            audit__application__owner=user
        )

    else:

        return None, None, None

    return (
        applications.distinct(),
        audits.distinct(),
        scan_jobs.distinct(),
    )


# ============================================================
# DASHBOARD SUMMARY
# ============================================================

def get_dashboard_summary_for_user(user):

    if not user or not user.is_authenticated:
        return None

    applications, audits, scan_jobs = (
        get_dashboard_querysets(user)
    )

    if applications is None:
        return None

    # --------------------------------------------------------
    # 1. FIND LATEST AUDIT USING PUBLIC AUDIT ID
    # --------------------------------------------------------

    latest_audit = Audit.objects.filter(
        application_id=OuterRef("pk")
    ).order_by(
        F("public_audit_id").desc(nulls_last=True),
        "-created_at",
        "-pk",
    )

    applications = applications.annotate(

        latest_audit_id=Subquery(
            latest_audit.values("pk")[:1]
        ),

        latest_audit_public_id=Subquery(
            latest_audit.values("public_audit_id")[:1]
        ),

        latest_audit_status=Subquery(
            latest_audit.values("status")[:1]
        ),

    )

    # --------------------------------------------------------
    # 2. GET REPORT OF THE LATEST AUDIT ONLY
    # --------------------------------------------------------

    latest_report = AuditReport.objects.filter(
        audit_id=OuterRef("latest_audit_id")
    )

    applications = applications.annotate(

        latest_report_status=Subquery(
            latest_report.values("status")[:1]
        ),

        latest_report_published=Subquery(
            latest_report.values("published")[:1]
        ),

    ).distinct()

    # --------------------------------------------------------
    # 3. TOTAL APPLICATIONS
    # --------------------------------------------------------

    total_applications = applications.count()

    # --------------------------------------------------------
    # 4. REJECTED / UNSUCCESSFUL APPLICATIONS
    #
    # Includes:
    # - Application rejected
    # - Auditor declined
    # - Failed application
    # - Latest audit declined
    # - Latest audit failed
    # --------------------------------------------------------

    rejected_applications = applications.filter(
        Q(
            status__in=UNSUCCESSFUL_APPLICATION_STATUSES
        )
        |
        Q(
            latest_audit_status__in=UNSUCCESSFUL_AUDIT_STATUSES
        )
    ).distinct()

    rejected_count = rejected_applications.count()

    # --------------------------------------------------------
    # 5. COMPLETED APPLICATIONS
    #
    # Includes:
    # - Audit completed
    # - Report generated
    # - Review completed
    # - Completed audit
    # - Published report
    #
    # Rejected applications cannot be counted as completed.
    # --------------------------------------------------------

    completed_applications = applications.exclude(
        pk__in=rejected_applications.values("pk")
    ).filter(

        # If an audit exists, use its latest workflow outcome.
        (
            Q(latest_audit_id__isnull=False)
            &
            (
                Q(
                    latest_audit_status__in=COMPLETED_AUDIT_STATUSES
                )
                |
                Q(
                    latest_report_status="REPORT_GENERATED"
                )
                |
                Q(
                    latest_report_published=True
                )
            )
        )

        |

        # If no audit exists, use application status.
        Q(
            latest_audit_id__isnull=True,
            status__in=COMPLETED_APPLICATION_STATUSES
        )

    ).distinct()

    completed_count = completed_applications.count()

    # --------------------------------------------------------
    # 6. IN-PROGRESS APPLICATIONS
    #
    # Remaining applications after completed and rejected.
    # This guarantees mathematical reconciliation.
    # --------------------------------------------------------

    in_progress_count = (
        total_applications
        - completed_count
        - rejected_count
    )

    # --------------------------------------------------------
    # 7. APPLICATION STATUS BREAKDOWN
    # --------------------------------------------------------

    application_status_breakdown = {
        status_value: applications.filter(
            status=status_value
        ).count()

        for status_value, label in Application.Status.choices
    }

    # --------------------------------------------------------
    # 8. APPLICATION DASHBOARD RESPONSE
    # --------------------------------------------------------

    result = {

        "total_applications": total_applications,

        "in_progress_applications": in_progress_count,

        "completed_applications": completed_count,

        "rejected_applications": rejected_count,

        "application_status_breakdown": (
            application_status_breakdown
        ),

        # Detailed unsuccessful breakdown.
        # These counts can overlap.

        "rejected_status_applications": applications.filter(
            status="rejected"
        ).count(),

        "auditor_declined_applications": applications.filter(
            Q(status="auditor_declined")
            |
            Q(latest_audit_status="declined")
        ).distinct().count(),

        "failed_applications": applications.filter(
            Q(status="failed")
            |
            Q(latest_audit_status="failed")
        ).distinct().count(),

        # Published reports belonging to latest audits.
        "published_report_applications": applications.filter(
            latest_report_published=True
        ).exclude(
            pk__in=rejected_applications.values("pk")
        ).distinct().count(),

    }

    # --------------------------------------------------------
    # 9. LEGACY APPLICATION STATUS COUNTS
    # Maintains compatibility with existing frontend fields.
    # --------------------------------------------------------

    legacy_application_statuses = [
        "pending",
        "approved",
        "pending_acceptance",
        "auditor_declined",
        "assigned",
        "rejected",
        "resubmitted",
        "in_progress",
        "audit_completed",
        "report_generated",
        "under_review",
        "ongoing_review",
        "review_completed",
        "failed",
    ]

    for status_value in legacy_application_statuses:

        result[f"{status_value}_applications"] = (
            applications.filter(
                status=status_value
            ).count()
        )

    # --------------------------------------------------------
    # 10. AUDIT DASHBOARD COUNTS
    # --------------------------------------------------------

    result.update({

        "total_audits": audits.distinct().count(),

        "pending_acceptance_audits": audits.filter(
            status="pending_acceptance"
        ).distinct().count(),

        "assigned_audits": audits.filter(
            status="assigned"
        ).distinct().count(),

        "declined_audits": audits.filter(
            status="declined"
        ).distinct().count(),

        "in_progress_audits": audits.filter(
            status="in_progress"
        ).distinct().count(),

        "audit_completed_audits": audits.filter(
            status="audit_completed"
        ).distinct().count(),

        "report_generated_audits": audits.filter(
            status="report_generated"
        ).distinct().count(),

        "under_review_audits": audits.filter(
            status="under_review"
        ).distinct().count(),

        "ongoing_review_audits": audits.filter(
            status="ongoing_review"
        ).distinct().count(),

        "review_completed_audits": audits.filter(
            status="review_completed"
        ).distinct().count(),

        "failed_audits": audits.filter(
            status="failed"
        ).distinct().count(),

        "completed_audits": audits.filter(
            status="COMPLETED"
        ).distinct().count(),

    })

    # --------------------------------------------------------
    # 11. SCAN JOB DASHBOARD COUNTS
    # --------------------------------------------------------

    result.update({

        "total_scan_jobs": scan_jobs.distinct().count(),

        "pending_scan_jobs": scan_jobs.filter(
            status="PENDING"
        ).distinct().count(),

        "running_scan_jobs": scan_jobs.filter(
            status="RUNNING"
        ).distinct().count(),

        "completed_scan_jobs": scan_jobs.filter(
            status="COMPLETED"
        ).distinct().count(),

        "failed_scan_jobs": scan_jobs.filter(
            status="FAILED"
        ).distinct().count(),

    })

    # --------------------------------------------------------
    # 12. RECONCILIATION CHECK
    # --------------------------------------------------------

    result["application_count_reconciled"] = (
        total_applications
        ==
        (
            in_progress_count
            + completed_count
            + rejected_count
        )
    )

    return {
    "total_applications": total_applications,
    "in_progress_applications": in_progress_count,
    "completed_applications": completed_count,
    "rejected_applications": rejected_count,
    }
