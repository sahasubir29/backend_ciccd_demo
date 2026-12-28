from django.db import transaction
from django.db.models import Q
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from applications.models import Application
from audits.models import Audit
from scanner.models import ScanJob
from users.models import User

from .utils import notify_dashboard_update


def get_admin_users():
    return User.objects.filter(
        is_active=True,
        role__name__in=["admin", "superadmin"],
    ).select_related("role")


def send_after_commit(event, message, user_ids):
    user_ids = list(set(user_ids))

    if not user_ids:
        return

    def send_notification():
        users = User.objects.filter(
            id__in=user_ids,
            is_active=True,
        ).select_related("role")

        notify_dashboard_update(
            event=event,
            message=message,
            users=users,
        )

    transaction.on_commit(send_notification)


def get_application_user_ids(application):
    """
    Return all users who should receive updates
    for an Application.
    """

    user_ids = set()

    # Admin / Superadmin
    user_ids.update(
        get_admin_users().values_list("id", flat=True)
    )

    # Application owner / Auditee
    if application.owner_id:
        user_ids.add(application.owner_id)

    # Application's assigned auditor
    if application.auditor_id:
        user_ids.add(application.auditor_id)

    # Auditors / reviewers of related audits
    audit_users = Audit.objects.filter(
        application=application
    ).values_list(
        "auditor_id",
        "reviewer_id",
    )

    for auditor_id, reviewer_id in audit_users:
        if auditor_id:
            user_ids.add(auditor_id)

        if reviewer_id:
            user_ids.add(reviewer_id)

    return user_ids


def get_audit_user_ids(audit):
    """
    Return all users who should receive updates
    for an Audit.
    """

    user_ids = set()

    # Admin / Superadmin
    user_ids.update(
        get_admin_users().values_list("id", flat=True)
    )

    # Auditor
    if audit.auditor_id:
        user_ids.add(audit.auditor_id)

    # Reviewer
    if audit.reviewer_id:
        user_ids.add(audit.reviewer_id)

    # User / Auditee
    if audit.application_id:
        owner_id = audit.application.owner_id

        if owner_id:
            user_ids.add(owner_id)

    # Person who assigned the audit
    if audit.assigned_by_id:
        user_ids.add(audit.assigned_by_id)

    return user_ids


def get_scan_job_user_ids(scan_job):
    """
    Return all users who should receive updates
    for a ScanJob.
    """

    user_ids = set()

    # Admin / Superadmin
    user_ids.update(
        get_admin_users().values_list("id", flat=True)
    )

    if not scan_job.audit_id:
        return user_ids

    audit = scan_job.audit

    # Auditor
    if audit.auditor_id:
        user_ids.add(audit.auditor_id)

    # Reviewer
    if audit.reviewer_id:
        user_ids.add(audit.reviewer_id)

    # Auditee / Application owner
    if audit.application_id:
        owner_id = audit.application.owner_id

        if owner_id:
            user_ids.add(owner_id)

    return user_ids


# ============================================================
# APPLICATION SIGNALS
# ============================================================

@receiver(post_save, sender=Application)
def application_saved(sender, instance, created, **kwargs):

    user_ids = get_application_user_ids(instance)

    send_after_commit(
        "application_created" if created else "application_updated",
        "Application dashboard data changed",
        user_ids,
    )


@receiver(post_delete, sender=Application)
def application_deleted(sender, instance, **kwargs):

    user_ids = get_application_user_ids(instance)

    send_after_commit(
        "application_deleted",
        "Application was deleted",
        user_ids,
    )


# ============================================================
# AUDIT SIGNALS
# ============================================================

@receiver(post_save, sender=Audit)
def audit_saved(sender, instance, created, **kwargs):

    user_ids = get_audit_user_ids(instance)

    send_after_commit(
        "audit_created" if created else "audit_updated",
        "Audit dashboard data changed",
        user_ids,
    )


@receiver(post_delete, sender=Audit)
def audit_deleted(sender, instance, **kwargs):

    user_ids = get_audit_user_ids(instance)

    send_after_commit(
        "audit_deleted",
        "Audit was deleted",
        user_ids,
    )


# ============================================================
# SCAN JOB SIGNALS
# ============================================================

@receiver(post_save, sender=ScanJob)
def scan_job_saved(sender, instance, created, **kwargs):

    user_ids = get_scan_job_user_ids(instance)

    send_after_commit(
        "scan_job_created" if created else "scan_job_updated",
        "Scanner dashboard data changed",
        user_ids,
    )


@receiver(post_delete, sender=ScanJob)
def scan_job_deleted(sender, instance, **kwargs):

    user_ids = get_scan_job_user_ids(instance)

    send_after_commit(
        "scan_job_deleted",
        "Scanner dashboard data changed",
        user_ids,
    )