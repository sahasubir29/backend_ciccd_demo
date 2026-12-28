from celery import shared_task

from .models import ConsentScan
from .pipeline.scanner import scan_website


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def run_consent_scan(self, scan_id):

    scan = ConsentScan.objects.get(
        id=scan_id
    )

    scan.status = "RUNNING"
    scan.save(
        update_fields=["status"]
    )

    try:

        result = scan_website(
            scan.url
        )

        scan.result = result

        scan.status = "COMPLETED"

        scan.save(
            update_fields=[
                "result",
                "status",
            ]
        )
        print("========== SCAN RESULT ==========")
        print(result)
        print("=================================")

        return result

    except Exception as exc:

        scan.status = "FAILED"
        scan.result = {
            "error": str(exc)
        }

        scan.save(
            update_fields=[
                "status",
                "result",
            ]
        )

        raise exc