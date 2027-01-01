"""Daily retention job for truck positions (personal data, 30 days)."""

from celery import shared_task


@shared_task(name="apps.tracking.tasks.prune_positions")
def prune_positions_task():
    from apps.tracking.service import prune_old_positions

    return {"deleted": prune_old_positions()}
