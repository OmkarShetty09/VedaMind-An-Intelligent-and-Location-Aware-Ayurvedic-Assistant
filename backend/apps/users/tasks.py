from datetime import timedelta

from celery import shared_task
from django.core.management import call_command
from django.db.models import Q
from django.utils import timezone

from .models import User


@shared_task
def send_consent_confirmation_email(user_id):
    """Placeholder: notify user their consent + data usage was recorded."""
    exists = User.objects.filter(id=user_id).exists()
    return "consent recorded" if exists else "user not found"


@shared_task
def deactivate_inactive_users(days=365):
    """Not scheduled. Accounts from before sign-ins were recorded have no last_login, so count from sign-up."""
    cutoff = timezone.now() - timedelta(days=days)
    inactive = Q(last_login__lt=cutoff) | Q(last_login__isnull=True, created_at__lt=cutoff)
    return User.objects.filter(inactive, is_active=True, is_staff=False).update(is_active=False)


@shared_task
def purge_expired_tokens():
    """Refresh tokens pile up in the blacklist tables on every rotation."""
    call_command("flushexpiredtokens")
