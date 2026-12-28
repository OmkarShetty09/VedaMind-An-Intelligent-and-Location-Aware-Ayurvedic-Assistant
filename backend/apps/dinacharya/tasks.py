import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from .models import DinacharyaRecommendation

logger = logging.getLogger(__name__)


@shared_task
def refresh_routines_for_users():
    """Regenerate the current routine of everyone who has one."""
    from apps.users.models import User

    from .services import generate_routine

    # Local dates run from a day behind UTC to a day ahead of it.
    since = timezone.now().date() - timedelta(days=1)
    user_ids = DinacharyaRecommendation.objects.filter(date__gte=since).values("user_id")
    done = 0
    for user in User.objects.filter(id__in=user_ids, is_active=True).iterator():
        try:
            generate_routine(user)
            done += 1
        except Exception:
            logger.exception("Routine refresh failed for one user")
    return {"refreshed": done}
