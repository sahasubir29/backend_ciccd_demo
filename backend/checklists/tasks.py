import logging
import requests

from celery import shared_task
from django.utils import timezone

from audits.models import Audit

from checklists.models import (
    ChecklistItem,
    AuditChecklistResult,
    AIEvaluationJob,
)

from checklists.services.ai_evaluator import (
    evaluate_checklists,
)

logger = logging.getLogger(__name__)


# ==========================================================
# CONFIGURATION
# ==========================================================

CONSOLIDATED_RESULT_URL = (
    "http://127.0.0.1:8001/api/audits/result/"
)


# ==========================================================
# SERIALIZE CHECKLIST
# ==========================================================

def build_checklist_data(audit):
    application_type = audit.application.type

    checklists = (
        ChecklistItem.objects
        .filter(
            status="published",
            application_types=application_type,
        )
        .select_related("domain")
        .prefetch_related(
            "evidence_mappings__evidence"
        )
        .order_by(
            "domain__id",
            "id",
        )
        .distinct()
    )

    data = []

    for checklist in checklists:
        evidence_items = []

        for mapping in checklist.evidence_mappings.all():
            evidence = mapping.evidence

            evidence_items.append(
                {
                    "evidence_id": evidence.id,
                    "name": evidence.name,
                    "description": evidence.description,
                    "collection_type": evidence.collection_type,
                    "data_provider": evidence.data_provider,
                    "field_type": evidence.field_type,
                    "options": evidence.options,
                    "severity": mapping.severity,
                    "required": mapping.is_required,
                    "order": mapping.order,
                    "guidance": mapping.guidance,
                    "dpdp_reference": mapping.dpdp_reference,
                }
            )

        data.append(
            {
                "checklist_id": checklist.id,
                "domain": {
                    "id": checklist.domain.id,
                    "name": checklist.domain.name,
                    "description": checklist.domain.description,
                },
                "clause": checklist.clause,
                "description": checklist.description,
                "version": checklist.version,
                "status": checklist.status,
                "application_type": {
                    "id": application_type.id,
                    "name": application_type.name,
                },
                "evidence": evidence_items,
            }
        )

    return data


# ==========================================================
# AI EVALUATION TASK
# ==========================================================

@shared_task(
    bind=True,
    queue="ai_evaluation",
    max_retries=2,
)
def run_ai_evaluation(
    self,
    public_audit_id,
):

    job = None

    try:

        # --------------------------------------------------
        # 1. GET AUDIT
        # --------------------------------------------------

        audit = Audit.objects.select_related(
            "application",
            "application__type",
        ).get(
            public_audit_id=public_audit_id,
        )

        # --------------------------------------------------
        # 2. CREATE / GET AI JOB
        # --------------------------------------------------

        job, created = AIEvaluationJob.objects.get_or_create(
            audit=audit,
            defaults={
                "status": "QUEUED",
            },
        )

        # --------------------------------------------------
        # 3. MARK RUNNING
        # --------------------------------------------------

        job.status = "RUNNING"
        job.error_message = None
        job.started_at = timezone.now()
        job.completed_at = None
        job.results_count = 0

        job.save(
            update_fields=[
                "status",
                "error_message",
                "started_at",
                "completed_at",
                "results_count",
                "updated_at",
            ]
        )

        logger.info(
            "AI evaluation started: %s",
            public_audit_id,
        )

        # --------------------------------------------------
        # 4. LOAD CHECKLISTS
        # --------------------------------------------------

        checklist_data = build_checklist_data(audit)

        if not checklist_data:

            raise ValueError(
                "No published checklist items found for "
                f"application type '{audit.application.type.name}'."
            )

        logger.info(
            "Loaded %s checklist items for %s",
            len(checklist_data),
            public_audit_id,
        )

        # --------------------------------------------------
        # 5. FETCH COMPLETE CONSOLIDATED AUDIT RESULT
        # --------------------------------------------------

        response = requests.get(
            f"{CONSOLIDATED_RESULT_URL}"
            f"{public_audit_id}/",
            timeout=60,
        )

        response.raise_for_status()

        consolidated_data = response.json()

        if not consolidated_data.get("success"):
            raise ValueError(
                "Consolidated audit API returned success=false."
            )

        logger.info(
            "Consolidated audit data loaded: %s",
            public_audit_id,
        )

        # --------------------------------------------------
        # 6. SEND CHECKLIST + COMPLETE AUDIT JSON TO QWEN
        # --------------------------------------------------

        ai_results = evaluate_checklists(
            checklist_data=checklist_data,
            consolidated_data=consolidated_data,
        )

        if not ai_results:
            raise ValueError(
                "AI evaluation returned zero results."
            )

        # --------------------------------------------------
        # 7. VALIDATE THAT EVERY CHECKLIST WAS EVALUATED
        # --------------------------------------------------

        expected_ids = {
            item["checklist_id"]
            for item in checklist_data
        }

        returned_ids = {
            item["checklist_id"]
            for item in ai_results
        }

        missing_ids = expected_ids - returned_ids

        if missing_ids:

            raise ValueError(
                "AI did not evaluate all checklist items. "
                f"Missing checklist IDs: {sorted(missing_ids)}"
            )

        # --------------------------------------------------
        # 8. SAVE AI RESULTS
        # --------------------------------------------------

        saved_count = 0

        for result in ai_results:

            checklist_id = result["checklist_id"]

            AuditChecklistResult.objects.update_or_create(

                audit=audit,

                checklist_id=checklist_id,

                defaults={

                    # -------------------------------
                    # AI RESULT
                    # -------------------------------

                    "ai_value": result["value"],

                    "ai_confidence": result.get(
                        "confidence"
                    ),

                    "ai_reason": result.get(
                        "reason",
                        "",
                    ),

                    "ai_evidence": result.get(
                        "evidence",
                        [],
                    ),

                    # -------------------------------
                    # MANUAL REVIEW
                    # -------------------------------

                    "requires_manual_review": (
                        result["value"]
                        == "NOT_EVALUATED"
                    ),

                    # -------------------------------
                    # FINAL
                    #
                    # Until auditor overrides it,
                    # final value = AI value.
                    # -------------------------------

                    "final_value": result["value"],
                },
            )

            saved_count += 1

        # --------------------------------------------------
        # 9. MARK JOB COMPLETED
        # --------------------------------------------------

        job.status = "COMPLETED"
        job.results_count = saved_count
        job.completed_at = timezone.now()

        job.save(
            update_fields=[
                "status",
                "results_count",
                "completed_at",
                "updated_at",
            ]
        )

        logger.info(
            "AI evaluation completed: %s | results=%s",
            public_audit_id,
            saved_count,
        )

        return {
            "success": True,
            "public_audit_id": public_audit_id,
            "status": "COMPLETED",
            "results_count": saved_count,
        }

    # ======================================================
    # FAILURE
    # ======================================================

    except Exception as exc:

        logger.exception(
            "AI evaluation failed: %s",
            public_audit_id,
        )

        if job:

            job.status = "FAILED"

            job.error_message = str(exc)

            job.save(
                update_fields=[
                    "status",
                    "error_message",
                    "updated_at",
                ]
            )

        raise