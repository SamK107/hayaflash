from celery import shared_task

from .services import processing


@shared_task(name="studio.process_job", queue="studio", soft_time_limit=90, time_limit=120)
def process_job(job_id: int) -> int:
    processing.run_job(job_id)
    return job_id


@shared_task(name="studio.cleanup", queue="studio")
def cleanup() -> dict:
    from .services import cleanup as svc

    return svc.run()
