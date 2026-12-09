"""Explicit operator maintenance; never reset an active rate window."""
from datetime import timedelta
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone
from core.models import QuotaCounter
from core.quotas import validate_configuration


def prune_old_counters(batch_size=1000):
    # Seven days exceeds all supported windows (the longest is one UTC day).
    # Lock and recheck candidates; a concurrently refreshed counter survives.
    cutoff = timezone.now() - timedelta(days=7)
    with transaction.atomic():
        ids = list(QuotaCounter.objects.select_for_update(skip_locked=True)
                   .filter(updated_at__lt=cutoff).order_by('pk')
                   .values_list('pk', flat=True)[:batch_size])
        deleted, _ = QuotaCounter.objects.filter(pk__in=ids, updated_at__lt=cutoff).delete()
    return deleted


class Command(BaseCommand):
    help = 'Validate quota configuration or explicitly prune up to 1000 stale counter rows.'

    def add_arguments(self, parser):
        parser.add_argument('--prune', action='store_true')

    def handle(self, *args, **options):
        try:
            validate_configuration()
        except Exception:
            raise CommandError('Invalid quota configuration.') from None
        if connection.vendor != 'postgresql':
            raise CommandError('PostgreSQL is required.')
        if options['prune']:
            self.stdout.write(f'Stale quota rows removed: {prune_old_counters()}')
        else:
            self.stdout.write('Quota configuration valid.')
