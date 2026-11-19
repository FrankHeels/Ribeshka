"""Expired public-form buckets: bounded cleanup, real locks, HTTP and idle worker.

Run sequentially with fishsite.settings_test and FISHSITE_SKIP_DOTENV=1. Only the
isolated PostgreSQL is used; notification backends below never send messages.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone as datetime_timezone
import hashlib
import io
from types import SimpleNamespace
import threading
import time
from unittest.mock import patch

import psycopg
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError, connections, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from content.consent_revisions import get_current_consent_revision
from inquiries.models import Inquiry
from integrations.models import NotificationOutbox, PublicFormRateLimit
from integrations.notifications.contracts import DeliveryResult
from integrations.notifications.queue import NotificationQueue
from integrations.notifications.worker import NotificationWorker
from integrations.public_forms import PublicFormRateLimited, consume_public_form_rate_limit


def cleanup(**kwargs):
    # Keep the missing API a behavior-level failure rather than a collection error.
    from integrations.public_forms import cleanup_public_form_rate_limits

    return cleanup_public_form_rate_limits(**kwargs)


class BucketFixtures:
    now = datetime(2030, 1, 15, 12, tzinfo=datetime_timezone.utc)

    def bucket(self, label, *, age=120, count=2):
        return PublicFormRateLimit.objects.create(
            bucket_key=hashlib.sha256(label.encode()).hexdigest(),
            window_started_at=self.now - timedelta(seconds=age),
            request_count=count,
        )

    def backlog(self, count):
        return PublicFormRateLimit.objects.bulk_create([
            PublicFormRateLimit(
                bucket_key=hashlib.sha256(f"backlog-{index}".encode()).hexdigest(),
                window_started_at=self.now - timedelta(seconds=120 + index),
                request_count=2,
            )
            for index in range(count)
        ])

    @staticmethod
    def request(address="192.0.2.10"):
        return SimpleNamespace(META={"REMOTE_ADDR": address})


@override_settings(PUBLIC_FORM_RATE_WINDOW_SECONDS=90)
class PublicFormCleanupTests(BucketFixtures, TransactionTestCase):
    def test_configured_cutoff_includes_equality_and_preserves_active_and_future_buckets(self):
        older = self.bucket("older", age=91)
        boundary = self.bucket("boundary", age=90)
        active = self.bucket("active", age=89.999999, count=7)
        future = self.bucket("future", age=-60, count=3)

        self.assertEqual(cleanup(now=self.now), 2)

        self.assertCountEqual(PublicFormRateLimit.objects.values_list("pk", flat=True), [active.pk, future.pk])
        self.assertFalse(PublicFormRateLimit.objects.filter(pk__in=[older.pk, boundary.pk]).exists())
        active.refresh_from_db()
        future.refresh_from_db()
        self.assertEqual(active.request_count, 7)
        self.assertEqual(future.request_count, 3)

    def test_default_clock_and_empty_cleanup_are_idempotent(self):
        expired = self.bucket("default-clock", age=90)
        with patch("integrations.public_forms.timezone.now", return_value=self.now):
            self.assertEqual(cleanup(), 1)
            self.assertEqual(cleanup(), 0)
            self.assertEqual(cleanup(), 0)
        self.assertFalse(PublicFormRateLimit.objects.filter(pk=expired.pk).exists())

    def test_nonpositive_configured_window_uses_one_second_minimum(self):
        for window in (0, -60):
            with self.subTest(window=window), override_settings(PUBLIC_FORM_RATE_WINDOW_SECONDS=window):
                expired = self.bucket(f"minimum-expired-{window}", age=1)
                active = self.bucket(f"minimum-active-{window}", age=0.999999)
                self.assertEqual(cleanup(now=self.now), 1)
                self.assertFalse(PublicFormRateLimit.objects.filter(pk=expired.pk).exists())
                self.assertTrue(PublicFormRateLimit.objects.filter(pk=active.pk).exists())
                active.delete()

    def test_small_batch_deletes_oldest_first_in_one_transaction_and_leaves_remainder(self):
        youngest = self.bucket("youngest-stale", age=91)
        middle = self.bucket("middle-stale", age=120)
        oldest = self.bucket("oldest-stale", age=180)
        connection = connections["default"]

        with CaptureQueriesContext(connection) as captured:
            removed = cleanup(now=self.now, batch_size=1)

        self.assertEqual(removed, 1)
        self.assertFalse(PublicFormRateLimit.objects.filter(pk=oldest.pk).exists())
        self.assertCountEqual(PublicFormRateLimit.objects.values_list("pk", flat=True), [middle.pk, youngest.pk])
        statements = [query["sql"].strip().upper() for query in captured]
        self.assertEqual(statements.count("BEGIN"), 1)
        self.assertEqual(statements.count("COMMIT"), 1)
        self.assertEqual(cleanup(now=self.now, batch_size=1), 1)
        self.assertTrue(PublicFormRateLimit.objects.filter(pk=youngest.pk).exists())
        self.assertEqual(cleanup(now=self.now, batch_size=1), 1)
        self.assertEqual(cleanup(now=self.now, batch_size=1), 0)

    def test_invalid_batch_sizes_raise_value_error_without_deleting(self):
        from integrations.public_forms import cleanup_public_form_rate_limits

        expired = self.bucket("invalid-batch")
        for batch_size in (0, -1, 1001, 1.5, "2", None, True):
            with self.subTest(batch_size=batch_size), self.assertRaises(ValueError):
                cleanup_public_form_rate_limits(now=self.now, batch_size=batch_size)
        self.assertTrue(PublicFormRateLimit.objects.filter(pk=expired.pk).exists())


@override_settings(PUBLIC_FORM_RATE_LIMIT=2, PUBLIC_FORM_RATE_WINDOW_SECONDS=90)
class PublicFormCleanupConcurrencyTests(BucketFixtures, TransactionTestCase):
    def consumer(self, request, barrier, pids=None):
        connections.close_all()
        try:
            connection = connections["default"]
            connection.ensure_connection()
            with connection.cursor() as cursor:
                cursor.execute("SET statement_timeout = '4s'")
            if pids is not None:
                pids.append(connection.connection.info.backend_pid)
            barrier.wait(timeout=5)
            try:
                consume_public_form_rate_limit(request, "wholesale")
            except PublicFormRateLimited:
                return False
            return True
        finally:
            connections.close_all()

    def seed_expired_client(self, request):
        with patch("integrations.public_forms.timezone.now", return_value=self.now - timedelta(seconds=90)):
            consume_public_form_rate_limit(request, "wholesale")
        bucket = PublicFormRateLimit.objects.get()
        PublicFormRateLimit.objects.filter(pk=bucket.pk).update(request_count=2)
        return bucket

    def test_locked_stale_row_is_skipped_promptly_and_concurrently_refreshed_row_survives(self):
        locked = self.bucket("locked", age=180)
        available = self.bucket("available", age=120)
        params = connections["default"].get_connection_params()
        with psycopg.connect(**params) as locker:
            locker.execute(
                "SELECT id FROM integrations_publicformratelimit WHERE id = %s FOR UPDATE",
                (locked.pk,),
            )
            # Bound a broken implementation's wait without timing-dependent sleeps.
            with connections["default"].cursor() as cursor:
                cursor.execute("SET statement_timeout = '1s'")
            try:
                self.assertEqual(cleanup(now=self.now, batch_size=1), 1)
            finally:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SET statement_timeout = 0")
            self.assertFalse(PublicFormRateLimit.objects.filter(pk=available.pk).exists())
            locker.execute(
                "UPDATE integrations_publicformratelimit SET window_started_at = %s, request_count = 1 WHERE id = %s",
                (self.now, locked.pk),
            )
            locker.commit()

        self.assertEqual(cleanup(now=self.now), 0)
        locked.refresh_from_db()
        self.assertEqual((locked.window_started_at, locked.request_count), (self.now, 1))

    def test_two_consumers_share_one_window_for_expired_or_already_deleted_bucket(self):
        for deleted in (False, True):
            with self.subTest(deleted=deleted):
                request = self.request()
                bucket = self.seed_expired_client(request)
                if deleted:
                    bucket.delete()
                barrier = threading.Barrier(3)
                with patch("integrations.public_forms.timezone.now", return_value=self.now):
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        futures = [pool.submit(self.consumer, request, barrier) for _ in range(2)]
                        barrier.wait(timeout=5)
                        self.assertEqual([future.result(timeout=6) for future in futures], [True, True])
                    with self.assertRaises(PublicFormRateLimited):
                        consume_public_form_rate_limit(request, "wholesale")
                bucket = PublicFormRateLimit.objects.get()
                self.assertEqual((bucket.window_started_at, bucket.request_count), (self.now, 2))
                bucket.delete()

    def test_consumers_waiting_for_cleanup_commit_recreate_only_one_shared_window(self):
        request = self.request()
        expired = self.seed_expired_client(request)
        deleted = threading.Event()
        release_cleanup = threading.Event()
        barrier = threading.Barrier(3)
        consumer_pids = []

        def hold_cleanup_commit():
            connections.close_all()
            try:
                with transaction.atomic():
                    removed = cleanup(now=self.now, batch_size=1)
                    deleted.set()
                    if not release_cleanup.wait(6):
                        raise AssertionError("Cleanup transaction was not released.")
                return removed
            finally:
                connections.close_all()

        with patch("integrations.public_forms.timezone.now", return_value=self.now):
            with ThreadPoolExecutor(max_workers=3) as pool:
                cleaning = pool.submit(hold_cleanup_commit)
                try:
                    # Propagate missing-API errors immediately, without a fixture timeout.
                    if not deleted.wait(1):
                        cleaning.result(timeout=1)
                    self.assertTrue(deleted.is_set(), "Cleanup did not delete its selected row.")
                    futures = [pool.submit(self.consumer, request, barrier, consumer_pids) for _ in range(2)]
                    barrier.wait(timeout=5)
                    deadline = time.monotonic() + 3
                    blocked_pids = set()
                    while time.monotonic() < deadline:
                        with connections["default"].cursor() as cursor:
                            cursor.execute(
                                "SELECT pid FROM pg_stat_activity WHERE pid = ANY(%s) AND wait_event_type = 'Lock'",
                                (consumer_pids,),
                            )
                            blocked_pids = {row[0] for row in cursor.fetchall()}
                        if blocked_pids == set(consumer_pids):
                            break
                        # A bounded state poll yields to both connections; no fixed race delay.
                        release_cleanup.wait(0.01)
                    self.assertEqual(blocked_pids, set(consumer_pids), "Both consumers must actually wait on database locks.")
                finally:
                    release_cleanup.set()
                self.assertEqual(cleaning.result(timeout=6), 1)
                self.assertEqual([future.result(timeout=6) for future in futures], [True, True])
            with self.assertRaises(PublicFormRateLimited):
                consume_public_form_rate_limit(request, "wholesale")
        current = PublicFormRateLimit.objects.get()
        self.assertNotEqual(current.pk, expired.pk)
        self.assertEqual((current.window_started_at, current.request_count), (self.now, 2))
        self.assertEqual(cleanup(now=self.now), 0)


@override_settings(PUBLIC_FORM_RATE_LIMIT=2, PUBLIC_FORM_RATE_WINDOW_SECONDS=90, TRUST_X_REAL_IP=False)
class PublicFormCleanupHTTPTests(BucketFixtures, TestCase):
    def session_form(self, address="192.0.2.20"):
        client = Client(enforce_csrf_checks=True, REMOTE_ADDR=address)
        response = client.get(reverse("inquiries:wholesale"))
        self.assertEqual(response.status_code, 200)
        return client, {
            **response.context["submission"],
            "csrfmiddlewaretoken": client.cookies["csrftoken"].value,
            "contact_name": "Cleanup regression",
            "phone": "+70000000123",
            "email": "cleanup@example.test",
            "consent": "yes",
        }

    def test_cleanup_preserves_cross_session_quota_until_window_expires(self):
        url = reverse("inquiries:wholesale")
        with patch("integrations.public_forms.timezone.now", return_value=self.now):
            # Session expiry must use the same synthetic clock as the POSTs.
            first, first_data = self.session_form()
            second, second_data = self.session_form()
            self.assertNotEqual(first.session.session_key, second.session.session_key)
            for client, data in ((first, first_data), (second, second_data)):
                rejected = client.post(url, {**data, "phone": ""})
                self.assertEqual(rejected.status_code, 400)
                self.assertIn("phone", rejected.context["field_errors"])
            active = PublicFormRateLimit.objects.get()
            stale = self.bucket("unrelated-stale")
            self.assertEqual(cleanup(now=self.now), 1)
            self.assertFalse(PublicFormRateLimit.objects.filter(pk=stale.pk).exists())
            active.refresh_from_db()
            self.assertEqual((active.window_started_at, active.request_count), (self.now, 2))
            self.assertEqual(second.post(url, second_data).status_code, 429)
            self.assertFalse(Inquiry.objects.exists())
            self.assertFalse(NotificationOutbox.objects.exists())
            # Independent IP and form kind remain usable despite the exhausted bucket.
            consume_public_form_rate_limit(self.request("192.0.2.21"), "wholesale")
            consume_public_form_rate_limit(self.request("192.0.2.20"), "retail")
            self.assertEqual(PublicFormRateLimit.objects.count(), 3)

        later = self.now + timedelta(seconds=90)
        with patch("integrations.public_forms.timezone.now", return_value=later):
            self.assertEqual(cleanup(now=later), 3)
            fresh, fresh_data = self.session_form()
            self.assertEqual(fresh.post(url, fresh_data).status_code, 302)
        inquiry = Inquiry.objects.get(submission_key=fresh_data["submission_key"])
        self.assertEqual(NotificationOutbox.objects.filter(inquiry=inquiry).count(), 1)
        self.assertEqual(PublicFormRateLimit.objects.get().request_count, 1)
        self.assertEqual(len(mail.outbox), 0)


@override_settings(PUBLIC_FORM_RATE_WINDOW_SECONDS=60)
class PublicFormCleanupWorkerTests(BucketFixtures, TransactionTestCase):
    def test_run_once_cleans_one_batch_and_throttles_across_deliveries_and_calls(self):
        self.backlog(1001)
        revision = get_current_consent_revision()
        for index in range(2):
            inquiry = Inquiry.objects.create(
                contact_name=f"Synthetic cleanup {index}", phone="+70000000123",
                privacy_consent=True, privacy_consent_at=self.now,
                privacy_consent_revision=revision,
            )
            NotificationOutbox.objects.create(inquiry=inquiry, next_attempt_at=self.now)
        observed_remaining = []

        class SyntheticBackend:
            backend_name = "cleanup-test"

            def send(inner_self, notification, *, delivery_key):
                observed_remaining.append(PublicFormRateLimit.objects.count())
                return DeliveryResult()

        clock = [self.now]
        queue = NotificationQueue(now=lambda: clock[0])
        worker = NotificationWorker(SyntheticBackend(), queue=queue, now=lambda: clock[0])
        self.assertEqual(worker.run_once(), 2)
        self.assertEqual(observed_remaining, [1, 1])
        self.assertEqual(PublicFormRateLimit.objects.count(), 1)
        self.assertEqual(worker.run_once(), 0)
        self.assertEqual(PublicFormRateLimit.objects.count(), 1)
        clock[0] += timedelta(seconds=60)
        self.assertEqual(worker.run_once(), 0)
        self.assertEqual(PublicFormRateLimit.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_idle_worker_uses_its_own_cleanup_deadline_despite_long_scan_and_notifications(self):
        self.backlog(1001)
        expires_at_60 = self.bucket("expires-at-60", age=0)
        expires_at_120 = self.bucket("expires-at-120", age=-60)
        clock = [self.now]
        stop = threading.Event()
        waits = []
        listener_state = {"listened": False, "closed": False}
        test = self

        class NoMessagesBackend:
            backend_name = "cleanup-no-messages"

            def send(inner_self, notification, *, delivery_key):
                raise AssertionError("An empty outbox must never send a message.")

        class ClockDrivenListener:
            def listen(inner_self):
                listener_state["listened"] = True

            def wait(inner_self, timeout, stop_event):
                waits.append(timeout)
                test.assertLessEqual(len(waits), 5, "Idle cleanup must not spin.")
                test.assertGreater(timeout, 0)
                if len(waits) == 1:
                    test.assertEqual(PublicFormRateLimit.objects.count(), 3)
                    test.bucket("inserted-after-startup", age=120)
                    clock[0] += timedelta(seconds=10)
                    return True
                if len(waits) in (2, 3):
                    test.assertEqual(PublicFormRateLimit.objects.count(), 4, "Notifications must not repeat a cleanup batch before its deadline.")
                    clock[0] += timedelta(seconds=49 if len(waits) == 2 else 1)
                    return len(waits) == 2
                if len(waits) == 4:
                    test.assertFalse(PublicFormRateLimit.objects.filter(pk=expires_at_60.pk).exists())
                    test.assertCountEqual(PublicFormRateLimit.objects.values_list("pk", flat=True), [expires_at_120.pk])
                    clock[0] += timedelta(seconds=60)
                    return False
                test.assertFalse(PublicFormRateLimit.objects.exists())
                stop_event.set()
                return False

            def close(inner_self):
                listener_state["closed"] = True

        # Deliberately different queue clock: housekeeping must use worker.now.
        queue = NotificationQueue(now=lambda: self.now - timedelta(days=365))
        worker = NotificationWorker(
            NoMessagesBackend(), queue=queue, now=lambda: clock[0],
            listener_factory=ClockDrivenListener, scan_interval=600, stop_event=stop,
        )
        # Remove the existing integration monitor's coincident 60-second wakeup.
        worker._next_integration_monitor_at = self.now + timedelta(days=1)
        worker.run()

        self.assertEqual(waits, [60, 50, 1, 60, 60])
        self.assertEqual(listener_state, {"listened": True, "closed": True})
        self.assertFalse(NotificationOutbox.objects.exists())
        self.assertEqual(len(mail.outbox), 0)


@override_settings(PUBLIC_FORM_RATE_WINDOW_SECONDS=60)
class PublicFormCleanupCommandTests(BucketFixtures, TestCase):
    def test_command_reports_only_removed_count_and_executes_one_default_batch(self):
        rows = self.backlog(1001)
        active = self.bucket("command-active", age=0, count=8)
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch("integrations.public_forms.timezone.now", return_value=self.now):
            call_command("cleanup_public_form_rate_limits", stdout=stdout, stderr=stderr)

        self.assertEqual(stdout.getvalue().strip(), "public_form_rate_limits_removed count=1000")
        self.assertEqual(stderr.getvalue(), "")
        self.assertCountEqual(PublicFormRateLimit.objects.values_list("pk", flat=True), [rows[0].pk, active.pk])
        for bucket in (rows[-1], active):
            self.assertNotIn(bucket.bucket_key, stdout.getvalue())
        active.refresh_from_db()
        self.assertEqual(active.request_count, 8)
        self.assertEqual(len(mail.outbox), 0)

    def test_command_database_failure_is_sanitized(self):
        self.bucket("database-error")
        stdout, stderr = io.StringIO(), io.StringIO()
        marker = "synthetic-db-password-must-not-be-exposed"

        def fail_bucket_query(execute, sql, params, many, context):
            if "integrations_publicformratelimit" in sql.lower():
                raise OperationalError(marker)
            return execute(sql, params, many, context)

        with connections["default"].execute_wrapper(fail_bucket_query):
            with self.assertRaisesMessage(CommandError, "public_form_rate_cleanup_database_unavailable") as caught:
                call_command("cleanup_public_form_rate_limits", stdout=stdout, stderr=stderr)
        self.assertNotIn(marker, str(caught.exception) + stdout.getvalue() + stderr.getvalue())
