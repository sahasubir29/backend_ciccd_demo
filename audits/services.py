from datetime import date

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date

from applications.models import Application
from users.models import User

from .models import Audit


ALLOWED_TRANSITIONS = {
    Audit.Status.PENDING_ACCEPTANCE: {
        Audit.Status.ASSIGNED,
        Audit.Status.DECLINED,
    },
    Audit.Status.ASSIGNED: {
        Audit.Status.IN_PROGRESS,
    },
    Audit.Status.IN_PROGRESS: {
        Audit.Status.AUDIT_COMPLETED,
    },
    Audit.Status.AUDIT_COMPLETED: {
        Audit.Status.UNDER_REVIEW,
    },
    Audit.Status.UNDER_REVIEW: {
        Audit.Status.ONGOING_REVIEW,
    },
    Audit.Status.ONGOING_REVIEW: {
        Audit.Status.REVIEW_COMPLETED,
    },
    Audit.Status.DECLINED: set(),
    Audit.Status.REVIEW_COMPLETED: set(),
    Audit.Status.FAILED: set(),
}


APPLICATION_STATUS_BY_AUDIT_STATUS = {
    Audit.Status.PENDING_ACCEPTANCE: (
        Application.Status.PENDING_ACCEPTANCE
    ),
    Audit.Status.ASSIGNED: Application.Status.ASSIGNED,
    Audit.Status.DECLINED: Application.Status.AUDITOR_DECLINED,
    Audit.Status.IN_PROGRESS: Application.Status.IN_PROGRESS,
    Audit.Status.AUDIT_COMPLETED: Application.Status.AUDIT_COMPLETED,
    Audit.Status.UNDER_REVIEW: Application.Status.UNDER_REVIEW,
    Audit.Status.ONGOING_REVIEW: Application.Status.ONGOING_REVIEW,
    Audit.Status.REVIEW_COMPLETED: Application.Status.REVIEW_COMPLETED,
    Audit.Status.FAILED: Application.Status.FAILED,
}


class AuditWorkflowError(Exception):
    status_code = 400
    code = "audit_workflow_error"

    def __init__(self, message, *, code=None, details=None):
        self.message = message
        self.details = details or {}

        if code:
            self.code = code

        super().__init__(message)


class AuditAuthorizationError(AuditWorkflowError):
    status_code = 403
    code = "not_authorized"


class AuditConflictError(AuditWorkflowError):
    status_code = 409
    code = "audit_conflict"


def _get_role_name(user):
    role = getattr(user, "role", None)
    role_name = getattr(role, "name", None)

    if not role_name:
        return None

    return role_name.lower()


def _require_admin(user):
    if _get_role_name(user) != "admin":
        raise AuditAuthorizationError(
            "Only an administrator can perform this action."
        )


def _require_auditor(user, message="Selected user is not an auditor."):
    if _get_role_name(user) != "auditor":
        raise AuditWorkflowError(
            message,
            code="invalid_auditor",
        )


def _require_actor(actor, expected_user_id, message):
    if not expected_user_id or actor.id != expected_user_id:
        raise AuditAuthorizationError(message)


def _normalize_deadline(value):
    if value in (None, ""):
        return None

    if isinstance(value, date):
        deadline = value
    else:
        deadline = parse_date(str(value))

    if deadline is None:
        raise AuditWorkflowError(
            "audit_deadline must be in YYYY-MM-DD format.",
            code="invalid_deadline",
        )

    if deadline < timezone.localdate():
        raise AuditWorkflowError(
            "audit_deadline cannot be in the past.",
            code="invalid_deadline",
        )

    return deadline


def _lock_audit(audit_id):
    return (
        Audit.objects
        .select_for_update(of=("self", "application"))
        .select_related(
            "application",
            "auditor",
            "reviewer",
            "assigned_by",
        )
        .get(id=audit_id)
    )


def _sync_application_status(audit, target_status):
    application = audit.application

    if application.status == target_status:
        return

    application.status = target_status
    application.save(update_fields=["status"])


def _transition(
    audit,
    *,
    to_status,
    audit_updates=None,
    allow_idempotent=False,
):
    current_status = audit.status

    if current_status == to_status:
        if not allow_idempotent:
            raise AuditWorkflowError(
                f"Audit is already in '{to_status}' status.",
                code="invalid_transition",
            )

        application_status = APPLICATION_STATUS_BY_AUDIT_STATUS[to_status]
        _sync_application_status(audit, application_status)
        return audit

    allowed_statuses = ALLOWED_TRANSITIONS.get(
        current_status,
        set(),
    )

    if to_status not in allowed_statuses:
        raise AuditWorkflowError(
            (
                f"Audit cannot transition from "
                f"'{current_status}' to '{to_status}'."
            ),
            code="invalid_transition",
        )

    updates = dict(audit_updates or {})
    updates["status"] = to_status
    updates["updated_at"] = timezone.now()

    for field_name, value in updates.items():
        setattr(audit, field_name, value)

    audit.save(update_fields=list(updates.keys()))

    application_status = APPLICATION_STATUS_BY_AUDIT_STATUS[to_status]
    _sync_application_status(audit, application_status)

    return audit


class AuditWorkflowService:
    
    @staticmethod
    @transaction.atomic
    def assign_audit(
        *,
        application_id,
        auditor_id,
        assigned_by,
        audit_deadline=None,
        remarks=None,
    ):
        _require_admin(assigned_by)

        application = (
            Application.objects
            .select_for_update()
            .get(id=application_id)
        )

        auditor = (
            User.objects
            .select_related("role")
            .get(id=auditor_id)
        )

        _require_auditor(auditor)

        deadline = _normalize_deadline(audit_deadline)
        normalized_remarks = str(remarks or "").strip()

        existing_audit = (
            Audit.objects
            .select_for_update()
            .filter(application=application)
            .exclude(
                status__in=[
                    Audit.Status.FAILED,
                    Audit.Status.DECLINED,
                ]
            )
            .first()
        )

        # Reassign an audit only while it is waiting for acceptance.
        if existing_audit:
            if existing_audit.status == Audit.Status.PENDING_ACCEPTANCE:
                existing_audit.auditor = auditor
                existing_audit.assigned_by = assigned_by
                existing_audit.audit_deadline = deadline
                existing_audit.remarks = normalized_remarks
                existing_audit.assignment_responded_at = None
                existing_audit.assignment_rejection_reason = None
                existing_audit.updated_at = timezone.now()

                existing_audit.save(
                    update_fields=[
                        "auditor",
                        "assigned_by",
                        "audit_deadline",
                        "remarks",
                        "assignment_responded_at",
                        "assignment_rejection_reason",
                        "updated_at",
                    ]
                )

                application.auditor = auditor
                application.status = Application.Status.PENDING_ACCEPTANCE
                application.save(
                    update_fields=[
                        "auditor",
                        "status",
                    ]
                )

                return existing_audit

            # Do not reassign accepted or ongoing audits.
            raise AuditConflictError(
                (
                    f"This application already has active audit "
                    f"#{existing_audit.id} with status "
                    f"'{existing_audit.status}'."
                ),
                code="application_already_assigned",
                details={
                    "audit_id": existing_audit.id,
                    "application_id": existing_audit.application_id,
                    "auditor_id": existing_audit.auditor_id,
                    "status": existing_audit.status,
                },
            )

        allowed_application_statuses = {
            Application.Status.APPROVED,
            Application.Status.AUDITOR_DECLINED,
        }

        if application.status not in allowed_application_statuses:
            raise AuditWorkflowError(
                (
                    "Only approved applications or applications declined "
                    "by an auditor can be assigned for audit."
                ),
                code="invalid_application_status",
            )

        audit = Audit.objects.create(
            application=application,
            auditor=auditor,
            assigned_by=assigned_by,
            status=Audit.Status.PENDING_ACCEPTANCE,
            audit_deadline=deadline,
            remarks=normalized_remarks,
        )

        application.auditor = auditor
        application.status = Application.Status.PENDING_ACCEPTANCE
        application.save(
            update_fields=[
                "auditor",
                "status",
            ]
        )

        return audit
    
    @staticmethod
    @transaction.atomic
    def accept_assignment(*, audit_id, actor):
        audit = _lock_audit(audit_id)

        _require_actor(
            actor,
            audit.auditor_id,
            "Only the selected auditor can accept this assignment.",
        )

        return _transition(
            audit,
            to_status=Audit.Status.ASSIGNED,
            audit_updates={
                "assignment_responded_at": timezone.now(),
                "assignment_rejection_reason": None,
            },
        )
    @staticmethod
    @transaction.atomic
    def reject_assignment(
        *,
        audit_id,
        actor,
        reason,
    ):
        audit = _lock_audit(audit_id)

        _require_actor(
            actor,
            audit.auditor_id,
            "Only the selected auditor can reject this assignment.",
        )

        rejection_reason = str(reason or "").strip()

        if not rejection_reason:
            raise AuditWorkflowError(
                "A rejection reason is required.",
                code="rejection_reason_required",
            )

        audit = _transition(
            audit,
            to_status=Audit.Status.DECLINED,
            audit_updates={
                "assignment_responded_at": timezone.now(),
                "assignment_rejection_reason": rejection_reason,
            },
        )

        application = audit.application
        application.auditor = None
        application.save(update_fields=["auditor"])

        return audit
    @staticmethod
    @transaction.atomic
    def start_audit(*, audit_id, actor):
        audit = _lock_audit(audit_id)

        _require_actor(
            actor,
            audit.auditor_id,
            "Only the assigned auditor can start this audit.",
        )

        return _transition(
            audit,
            to_status=Audit.Status.IN_PROGRESS,
            allow_idempotent=True,
        )

    @staticmethod
    @transaction.atomic
    def submit_for_review(*, audit_id, actor):
        audit = _lock_audit(audit_id)

        _require_actor(
            actor,
            audit.auditor_id,
            "Only the assigned auditor can submit this audit.",
        )

        return _transition(
            audit,
            to_status=Audit.Status.AUDIT_COMPLETED,
            audit_updates={
                "audit_completed_at": timezone.now(),
            },
        )

    @staticmethod
    @transaction.atomic
    def assign_reviewer(
        *,
        audit_id,
        reviewer_id,
        actor,
    ):
        _require_admin(actor)

        audit = _lock_audit(audit_id)

        if audit.reviewer_id:
            raise AuditConflictError(
                "A reviewer has already been assigned.",
                code="reviewer_already_assigned",
            )

        reviewer = (
            User.objects
            .select_related("role")
            .get(id=reviewer_id)
        )

        _require_auditor(
            reviewer,
            "Reviewer must have the auditor role.",
        )

        if reviewer.id == audit.auditor_id:
            raise AuditWorkflowError(
                "Reviewer cannot be the same user as the auditor.",
                code="reviewer_is_auditor",
            )

        return _transition(
            audit,
            to_status=Audit.Status.UNDER_REVIEW,
            audit_updates={
                "reviewer": reviewer,
            },
        )

    @staticmethod
    @transaction.atomic
    def start_review(*, audit_id, actor):
        audit = _lock_audit(audit_id)

        _require_actor(
            actor,
            audit.reviewer_id,
            "Only the assigned reviewer can start this review.",
        )

        return _transition(
            audit,
            to_status=Audit.Status.ONGOING_REVIEW,
            allow_idempotent=True,
        )

    @staticmethod
    @transaction.atomic
    def complete_review(
        *,
        audit_id,
        actor,
        remarks="",
    ):
        audit = _lock_audit(audit_id)

        _require_actor(
            actor,
            audit.reviewer_id,
            "Only the assigned reviewer can complete this review.",
        )

        return _transition(
            audit,
            to_status=Audit.Status.REVIEW_COMPLETED,
            audit_updates={
                "reviewed_at": timezone.now(),
                "remarks": remarks or "",
            },
        )