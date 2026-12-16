"""Bound disposable Beat wake-ups for the single-scheduler Redis deployment."""
import logging
import time
from functools import cached_property

import redis
from celery.beat import PersistentScheduler

LOG = logging.getLogger(__name__)
READY_LIMIT = 8


class BoundedScheduler(PersistentScheduler):
    """Single publisher guard; PostgreSQL remains the durable job queue."""

    @cached_property
    def depth_client(self):
        return redis.Redis.from_url(
            self.app.conf.broker_url, socket_connect_timeout=2,
            socket_timeout=2, retry_on_timeout=False,
        )

    def ready_depth(self):
        # Match Kombu Redis default priority buckets, including priority zero.
        options = self.app.conf.broker_transport_options or {}
        if options.get('global_keyprefix'):
            raise ValueError('Unsupported broker key prefix')
        steps = options.get('priority_steps', [0, 3, 6, 9])
        sep = options.get('sep', '\x06\x16')
        queue = self.app.conf.task_default_queue
        with self.depth_client.pipeline(transaction=False) as pipe:
            for priority in steps:
                pipe.llen(queue if priority == 0 else f'{queue}{sep}{priority}')
            return sum(pipe.execute())

    def _skip(self, entry, advance, reason):
        # Beat tick already reserves an entry before apply_entry; direct callers
        # using advance=True must reserve exactly once, even on a skipped tick.
        if advance:
            self.reserve(entry)
        now = time.monotonic()
        if now >= getattr(self, '_next_guard_log', 0):
            LOG.warning('Beat wake-up skipped: %s', reason)
            self._next_guard_log = now + 60
        return None

    def apply_async(self, entry, producer=None, advance=True, **kwargs):
        try:
            depth = self.ready_depth()
        except (redis.exceptions.RedisError, OSError, ValueError):
            return self._skip(entry, advance, 'broker depth unavailable')
        if depth >= READY_LIMIT:
            return self._skip(entry, advance, 'ready queue at capacity')
        return super().apply_async(entry, producer=producer, advance=advance, **kwargs)
