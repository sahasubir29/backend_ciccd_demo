from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from applications.models import Application
from roles.models import Role
from users.models import User

from .models import Audit
from .services import (
    AuditAuthorizationError,
    AuditConflictError,
    AuditWorkflowError,
    AuditWorkflowService,
)


class AuditWorkflowServiceTests(TestCase):
    def setUp(self):
        self.admin_role = Role.objects.create(name="admin")
        self.auditor_role = Role.objects.create(name="auditor")
        self.user_role = Role.objects.create(name="user")

        self.admin = User.objects.create_user(
            username="workflow_admin",
            email="workflow-admin@example.com",
            password="test-password",
            role=self.admin_role,
            status="approved",
        )

        self.auditor = User.objects.create_user(
            username="workflow_auditor",
            email="workflow-auditor@example.com",
            password="test-password",
            role=self.auditor_role,
            status="approved",
        )

        self.reviewer = User.objects.create_user(
            username="workflow_reviewer",
            email="workflow-reviewer@example.com",
            password="test-password",
            role=self.auditor_role,
            status="approved",
        )

        self.owner = User.objects.create_user(
            username="workflow_owner",
            email="workflow-owner@example.com",
            password="test-password",
            role=self.user_role,
            status="approved",
        )

        self.application = Application.objects.create(
            name="Workflow Test Application",
            description="Application used for workflow tests.",
            environment="test",
            owner=self.owner,
            status=Application.Status.APPROVED,
            data_categories="Personal data",
        )

        self.deadline = timezone.localdate() + timedelta(days=7)

    def assign_audit(self):
        return AuditWorkflowService.assign_audit(
            application_id=self.application.id,
            auditor_id=self.auditor.id,
            assigned_by=self.admin,
            audit_deadline=self.deadline,
        )

    def accept_assignment(self, audit):
        return AuditWorkflowService.accept_assignment(
            audit_id=audit.id,
            actor=self.auditor,
        )

    def test_assign_audit_creates_pending_acceptance(self):
        audit = self.assign_audit()

        audit.refresh_from_db()
        self.application.refresh_from_db()

        self.assertEqual(
            audit.status,
            Audit.Status.PENDING_ACCEPTANCE,
        )
        self.assertEqual(
            self.application.status,
            Application.Status.PENDING_ACCEPTANCE,
        )
        self.assertEqual(
            self.application.auditor_id,
            self.auditor.id,
        )
        self.assertIsNone(audit.assignment_responded_at)
        self.assertIsNone(audit.assignment_rejection_reason)

    def test_selected_auditor_can_accept_assignment(self):
        audit = self.assign_audit()

        audit = self.accept_assignment(audit)

        audit.refresh_from_db()
        self.application.refresh_from_db()

        self.assertEqual(
            audit.status,
            Audit.Status.ASSIGNED,
        )
        self.assertEqual(
            self.application.status,
            Application.Status.ASSIGNED,
        )
        self.assertIsNotNone(audit.assignment_responded_at)
        self.assertIsNone(audit.assignment_rejection_reason)

    def test_selected_auditor_can_reject_assignment(self):
        audit = self.assign_audit()

        audit = AuditWorkflowService.reject_assignment(
            audit_id=audit.id,
            actor=self.auditor,
            reason="I am unavailable during this period.",
        )

        audit.refresh_from_db()
        self.application.refresh_from_db()

        self.assertEqual(
            audit.status,
            Audit.Status.DECLINED,
        )
        self.assertEqual(
            self.application.status,
            Application.Status.AUDITOR_DECLINED,
        )
        self.assertIsNone(self.application.auditor_id)
        self.assertEqual(
            audit.assignment_rejection_reason,
            "I am unavailable during this period.",
        )
        self.assertIsNotNone(audit.assignment_responded_at)

    def test_rejection_requires_reason(self):
        audit = self.assign_audit()

        with self.assertRaises(AuditWorkflowError) as raised:
            AuditWorkflowService.reject_assignment(
                audit_id=audit.id,
                actor=self.auditor,
                reason="   ",
            )

        self.assertEqual(
            raised.exception.code,
            "rejection_reason_required",
        )

        audit.refresh_from_db()
        self.application.refresh_from_db()

        self.assertEqual(
            audit.status,
            Audit.Status.PENDING_ACCEPTANCE,
        )
        self.assertEqual(
            self.application.status,
            Application.Status.PENDING_ACCEPTANCE,
        )
        self.assertIsNone(audit.assignment_responded_at)

    def test_other_auditor_cannot_accept_assignment(self):
        audit = self.assign_audit()

        with self.assertRaises(AuditAuthorizationError):
            AuditWorkflowService.accept_assignment(
                audit_id=audit.id,
                actor=self.reviewer,
            )

        audit.refresh_from_db()

        self.assertEqual(
            audit.status,
            Audit.Status.PENDING_ACCEPTANCE,
        )

    def test_other_auditor_cannot_reject_assignment(self):
        audit = self.assign_audit()

        with self.assertRaises(AuditAuthorizationError):
            AuditWorkflowService.reject_assignment(
                audit_id=audit.id,
                actor=self.reviewer,
                reason="Not my assignment.",
            )

        audit.refresh_from_db()

        self.assertEqual(
            audit.status,
            Audit.Status.PENDING_ACCEPTANCE,
        )

    def test_pending_assignment_cannot_be_started(self):
        audit = self.assign_audit()

        with self.assertRaises(AuditWorkflowError) as raised:
            AuditWorkflowService.start_audit(
                audit_id=audit.id,
                actor=self.auditor,
            )

        self.assertEqual(
            raised.exception.code,
            "invalid_transition",
        )

        audit.refresh_from_db()
        self.application.refresh_from_db()

        self.assertEqual(
            audit.status,
            Audit.Status.PENDING_ACCEPTANCE,
        )
        self.assertEqual(
            self.application.status,
            Application.Status.PENDING_ACCEPTANCE,
        )

    def test_complete_workflow(self):
        audit = self.assign_audit()
        audit = self.accept_assignment(audit)

        audit = AuditWorkflowService.start_audit(
            audit_id=audit.id,
            actor=self.auditor,
        )
        self.assertEqual(
            audit.status,
            Audit.Status.IN_PROGRESS,
        )

        audit = AuditWorkflowService.submit_for_review(
            audit_id=audit.id,
            actor=self.auditor,
        )
        self.assertEqual(
            audit.status,
            Audit.Status.AUDIT_COMPLETED,
        )
        self.assertIsNotNone(audit.audit_completed_at)

        audit = AuditWorkflowService.assign_reviewer(
            audit_id=audit.id,
            reviewer_id=self.reviewer.id,
            actor=self.admin,
        )
        self.assertEqual(
            audit.status,
            Audit.Status.UNDER_REVIEW,
        )
        self.assertEqual(
            audit.reviewer_id,
            self.reviewer.id,
        )

        audit = AuditWorkflowService.start_review(
            audit_id=audit.id,
            actor=self.reviewer,
        )
        self.assertEqual(
            audit.status,
            Audit.Status.ONGOING_REVIEW,
        )

        audit = AuditWorkflowService.complete_review(
            audit_id=audit.id,
            actor=self.reviewer,
            remarks="Evidence verified.",
        )

        audit.refresh_from_db()
        self.application.refresh_from_db()

        self.assertEqual(
            audit.status,
            Audit.Status.REVIEW_COMPLETED,
        )
        self.assertEqual(
            self.application.status,
            Application.Status.REVIEW_COMPLETED,
        )
        self.assertEqual(
            audit.remarks,
            "Evidence verified.",
        )
        self.assertIsNotNone(audit.reviewed_at)

    def test_audit_cannot_be_submitted_before_starting(self):
        audit = self.assign_audit()
        audit = self.accept_assignment(audit)

        with self.assertRaises(AuditWorkflowError) as raised:
            AuditWorkflowService.submit_for_review(
                audit_id=audit.id,
                actor=self.auditor,
            )

        self.assertEqual(
            raised.exception.code,
            "invalid_transition",
        )

        audit.refresh_from_db()
        self.application.refresh_from_db()

        self.assertEqual(
            audit.status,
            Audit.Status.ASSIGNED,
        )
        self.assertEqual(
            self.application.status,
            Application.Status.ASSIGNED,
        )

    def test_wrong_user_cannot_start_accepted_audit(self):
        audit = self.assign_audit()
        audit = self.accept_assignment(audit)

        with self.assertRaises(AuditAuthorizationError):
            AuditWorkflowService.start_audit(
                audit_id=audit.id,
                actor=self.reviewer,
            )

        audit.refresh_from_db()

        self.assertEqual(
            audit.status,
            Audit.Status.ASSIGNED,
        )

    def test_non_admin_cannot_assign_audit(self):
        with self.assertRaises(AuditAuthorizationError):
            AuditWorkflowService.assign_audit(
                application_id=self.application.id,
                auditor_id=self.auditor.id,
                assigned_by=self.owner,
                audit_deadline=self.deadline,
            )

        self.assertEqual(Audit.objects.count(), 0)

        self.application.refresh_from_db()

        self.assertEqual(
            self.application.status,
            Application.Status.APPROVED,
        )

    def test_auditor_cannot_review_own_audit(self):
        audit = self.assign_audit()
        audit = self.accept_assignment(audit)

        AuditWorkflowService.start_audit(
            audit_id=audit.id,
            actor=self.auditor,
        )

        AuditWorkflowService.submit_for_review(
            audit_id=audit.id,
            actor=self.auditor,
        )

        with self.assertRaises(AuditWorkflowError) as raised:
            AuditWorkflowService.assign_reviewer(
                audit_id=audit.id,
                reviewer_id=self.auditor.id,
                actor=self.admin,
            )

        self.assertEqual(
            raised.exception.code,
            "reviewer_is_auditor",
        )

        audit.refresh_from_db()

        self.assertIsNone(audit.reviewer_id)
        self.assertEqual(
            audit.status,
            Audit.Status.AUDIT_COMPLETED,
        )

    def test_start_audit_is_idempotent(self):
        audit = self.assign_audit()
        audit = self.accept_assignment(audit)

        AuditWorkflowService.start_audit(
            audit_id=audit.id,
            actor=self.auditor,
        )

        audit = AuditWorkflowService.start_audit(
            audit_id=audit.id,
            actor=self.auditor,
        )

        self.assertEqual(
            audit.status,
            Audit.Status.IN_PROGRESS,
        )
        self.assertEqual(
            Audit.objects.filter(
                application=self.application
            ).count(),
            1,
        )

    def test_past_deadline_is_rejected(self):
        past_deadline = timezone.localdate() - timedelta(days=1)

        with self.assertRaises(AuditWorkflowError) as raised:
            AuditWorkflowService.assign_audit(
                application_id=self.application.id,
                auditor_id=self.auditor.id,
                assigned_by=self.admin,
                audit_deadline=past_deadline,
            )

        self.assertEqual(
            raised.exception.code,
            "invalid_deadline",
        )
        self.assertEqual(Audit.objects.count(), 0)

    def test_duplicate_audit_assignment_is_rejected(self):
        first_audit = self.assign_audit()

        with self.assertRaises(AuditConflictError) as raised:
            AuditWorkflowService.assign_audit(
                application_id=self.application.id,
                auditor_id=self.reviewer.id,
                assigned_by=self.admin,
                audit_deadline=self.deadline,
            )

        self.assertEqual(
            raised.exception.code,
            "application_already_assigned",
        )
        self.assertEqual(
            Audit.objects
            .filter(application=self.application)
            .exclude(
                status__in=[
                    Audit.Status.FAILED,
                    Audit.Status.DECLINED,
                ]
            )
            .count(),
            1,
        )

        first_audit.refresh_from_db()

        self.assertEqual(
            first_audit.auditor_id,
            self.auditor.id,
        )

    def test_database_rejects_second_active_audit(self):
        self.assign_audit()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Audit.objects.create(
                    application=self.application,
                    auditor=self.reviewer,
                    assigned_by=self.admin,
                    status=Audit.Status.PENDING_ACCEPTANCE,
                    audit_deadline=self.deadline,
                )

        self.assertEqual(
            Audit.objects
            .filter(application=self.application)
            .exclude(
                status__in=[
                    Audit.Status.FAILED,
                    Audit.Status.DECLINED,
                ]
            )
            .count(),
            1,
        )

    def test_new_assignment_allowed_after_rejection(self):
        first_audit = self.assign_audit()

        AuditWorkflowService.reject_assignment(
            audit_id=first_audit.id,
            actor=self.auditor,
            reason="Unavailable.",
        )

        second_audit = AuditWorkflowService.assign_audit(
            application_id=self.application.id,
            auditor_id=self.reviewer.id,
            assigned_by=self.admin,
            audit_deadline=self.deadline,
        )

        first_audit.refresh_from_db()
        second_audit.refresh_from_db()
        self.application.refresh_from_db()

        self.assertEqual(
            first_audit.status,
            Audit.Status.DECLINED,
        )
        self.assertEqual(
            second_audit.status,
            Audit.Status.PENDING_ACCEPTANCE,
        )
        self.assertEqual(
            second_audit.auditor_id,
            self.reviewer.id,
        )
        self.assertEqual(
            self.application.auditor_id,
            self.reviewer.id,
        )
        self.assertEqual(
            self.application.status,
            Application.Status.PENDING_ACCEPTANCE,
        )