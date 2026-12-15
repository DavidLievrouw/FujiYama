import io
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import override_settings
from wagtail.models import Page, Site

from core import bootstrap, jobs
from core.locks import LockNotAcquired, advisory_lock, lock_is_free
from core.management.commands.seed_content import clear_media
from core.models import HomePage, JobState
from training.models import TrainingGroup

CMS_DIR = Path(__file__).resolve().parents[2]


class TestBootstrap:
    def test_base_content_is_created_once(self, db):
        bootstrap.ensure_base_content()
        bootstrap.ensure_base_content()
        assert HomePage.objects.count() == 1
        assert Site.objects.count() == 1
        assert Site.objects.get().root_page.specific == HomePage.objects.get()
        assert list(TrainingGroup.objects.values_list("name", flat=True)) == ["Senioren (12+)", "Junioren (6+)"]
        assert Page.objects.filter(slug="home").count() == 1

    def test_site_hostname_follows_site_url_without_touching_content(self, db):
        home = bootstrap.ensure_base_content()
        Site.objects.update(hostname="old.example", port=1234)
        with override_settings(SITE_HOSTNAME="new.example", SITE_PORT=443):
            bootstrap.ensure_base_content()
        site = Site.objects.get()
        assert (site.hostname, site.port) == ("new.example", 443)
        assert site.root_page_id == home.pk

    def test_initial_admin_is_created_only_when_none_exists(self, db):
        with override_settings(
            INITIAL_ADMIN_EMAIL="first@example.test", INITIAL_ADMIN_PASSWORD="a long enough passphrase"
        ):
            assert bootstrap.ensure_initial_admin() == "created"
            user = get_user_model().objects.get(email="first@example.test")
            assert user.is_superuser and user.must_change_password
            assert bootstrap.ensure_initial_admin() == "exists"

    def test_existing_accounts_are_never_overwritten(self, db):
        get_user_model().objects.create_superuser(email="owner@example.test", password="owner passphrase 1")
        with override_settings(INITIAL_ADMIN_EMAIL="owner@example.test", INITIAL_ADMIN_PASSWORD="another passphrase"):
            assert bootstrap.ensure_initial_admin() == "exists"
        assert get_user_model().objects.get().check_password("owner passphrase 1")

    def test_weak_initial_password_is_rejected(self, db):
        with override_settings(INITIAL_ADMIN_EMAIL="first@example.test", INITIAL_ADMIN_PASSWORD="short"):
            with pytest.raises(ValueError, match="password rules"):
                bootstrap.ensure_initial_admin()
        assert not get_user_model().objects.exists()


class TestSeedContentGuards:
    """The destructive reset must refuse before touching anything or printing anything."""

    def test_refused_without_confirmation(self, db, capsys):
        with override_settings(DEBUG=True), pytest.raises(CommandError, match="--confirm-reset"):
            call_command("seed_content")
        assert capsys.readouterr().out == ""

    def test_refused_with_wrong_confirmation(self, db):
        with override_settings(DEBUG=True), pytest.raises(CommandError, match="--confirm-reset"):
            call_command("seed_content", confirm_reset="wrong")

    def test_refused_in_production_like_settings(self, db, monkeypatch, capsys):
        monkeypatch.delenv("ALLOW_DESTRUCTIVE_RESET", raising=False)
        with override_settings(DEBUG=False), pytest.raises(CommandError, match="production-like"):
            call_command("seed_content", confirm_reset=connection.settings_dict["NAME"])
        assert capsys.readouterr().out == ""

    def test_refused_without_initial_admin_settings(self, db):
        with override_settings(DEBUG=True, INITIAL_ADMIN_EMAIL="", INITIAL_ADMIN_PASSWORD=""):
            with pytest.raises(CommandError, match="INITIAL_ADMIN"):
                call_command("seed_content", confirm_reset=connection.settings_dict["NAME"])


class TestClearMedia:
    def test_removes_content_but_keeps_the_root(self, tmp_path):
        root = tmp_path / "a" / "media"
        (root / "images").mkdir(parents=True)
        (root / "images" / "x.jpg").write_bytes(b"x")
        (root / "y.txt").write_bytes(b"y")
        assert clear_media(root) == 2
        assert root.is_dir() and not any(root.iterdir())

    def test_refuses_symbolic_links(self, tmp_path):
        root = tmp_path / "a" / "media"
        root.mkdir(parents=True)
        outside = tmp_path / "a" / "outside"
        outside.mkdir()
        (outside / "keep.txt").write_text("keep")
        try:
            (root / "link").symlink_to(outside, target_is_directory=True)
        except OSError:
            pytest.skip("symbolic links are not available")
        with pytest.raises(CommandError, match="symbolic links"):
            clear_media(root)
        assert (outside / "keep.txt").exists()

    def test_refuses_a_shallow_root(self):
        with pytest.raises(CommandError, match="unsafe"):
            clear_media(Path(Path.cwd().anchor))


class TestAdvisoryLock:
    def test_lock_is_exclusive_and_released(self, db):
        name = "fujiyama:test-lock"
        with advisory_lock(name, 5):
            assert not lock_is_free(name)
            with pytest.raises(LockNotAcquired):
                with advisory_lock(name, 0):
                    pass
        assert lock_is_free(name)

    def test_lock_is_released_when_the_body_fails(self, db):
        name = "fujiyama:test-lock-error"
        with pytest.raises(RuntimeError):
            with advisory_lock(name, 5):
                raise RuntimeError("boom")
        assert lock_is_free(name)


class TestJobs:
    DAILY = ("clear_sessions", "clear_login_attempts", "purge_messages")

    def test_due_instant_follows_brussels_time_across_dst(self):
        winter = datetime(2025, 1, 15, 12, 0, tzinfo=UTC)
        summer = datetime(2025, 7, 15, 12, 0, tzinfo=UTC)
        assert jobs.latest_due_instant(winter) == datetime(2025, 1, 15, 2, 5, tzinfo=UTC)
        assert jobs.latest_due_instant(summer) == datetime(2025, 7, 15, 1, 5, tzinfo=UTC)
        assert jobs.latest_due_instant(datetime(2025, 7, 15, 0, 30, tzinfo=UTC)) == datetime(
            2025, 7, 14, 1, 5, tzinfo=UTC
        )

    def test_dst_change_nights(self):
        spring = datetime(2025, 3, 30, 12, 0, tzinfo=UTC)  # clocks moved forward at 02:00 that night
        autumn = datetime(2025, 10, 26, 12, 0, tzinfo=UTC)
        assert jobs.latest_due_instant(spring) == datetime(2025, 3, 30, 1, 5, tzinfo=UTC)
        assert jobs.latest_due_instant(autumn) == datetime(2025, 10, 26, 2, 5, tzinfo=UTC)

    def test_year_boundary(self):
        assert jobs.latest_due_instant(datetime(2026, 1, 1, 0, 10, tzinfo=UTC)) == datetime(
            2025, 12, 31, 2, 5, tzinfo=UTC
        )

    def test_daily_tasks_run_once_then_wait_for_the_next_day(self, db):
        first = datetime(2025, 1, 15, 12, 0, tzinfo=UTC)
        assert jobs.run_pass(first) == {"contact_notifications": True, **dict.fromkeys(self.DAILY, True)}
        assert jobs.run_pass(datetime(2025, 1, 15, 13, 0, tzinfo=UTC)) == {"contact_notifications": True}
        assert set(jobs.run_pass(datetime(2025, 1, 16, 2, 6, tzinfo=UTC))) == {"contact_notifications", *self.DAILY}

    def test_long_outage_causes_one_catch_up(self, db):
        jobs.run_pass(datetime(2025, 1, 1, 12, 0, tzinfo=UTC))
        assert set(jobs.run_pass(datetime(2025, 3, 1, 12, 0, tzinfo=UTC))) == {"contact_notifications", *self.DAILY}
        assert jobs.run_pass(datetime(2025, 3, 1, 12, 5, tzinfo=UTC)) == {"contact_notifications": True}

    def test_failure_stores_only_an_error_code(self, db, monkeypatch):
        def explode():
            raise ValueError("contains private@example.test")

        monkeypatch.setattr(jobs, "POLL_TASKS", ())
        monkeypatch.setattr(jobs, "DAILY_TASKS", (jobs.Task("explode", explode),))
        assert jobs.run_pass(datetime(2025, 1, 15, 12, 0, tzinfo=UTC)) == {"explode": False}
        state = JobState.objects.get(name="explode")
        assert state.last_error_code == "ValueError"
        assert state.last_success_at is None

    def test_expired_login_attempts_are_removed_but_active_blocks_stay(self, db):
        from datetime import timedelta

        from axes.models import AccessAttempt
        from django.utils import timezone

        old = AccessAttempt.objects.create(username="a@example.test", ip_address="203.0.113.1", failures_since_start=5)
        fresh = AccessAttempt.objects.create(
            username="b@example.test", ip_address="203.0.113.2", failures_since_start=5
        )
        AccessAttempt.objects.filter(pk=old.pk).update(attempt_time=timezone.now() - timedelta(hours=1))
        jobs.clear_expired_login_attempts()
        assert list(AccessAttempt.objects.values_list("pk", flat=True)) == [fresh.pk]


class TestHealthcheckScripts:
    def run_jobs_check(self, state_dir):
        env = {**os.environ, "JOBS_STATE_DIR": str(state_dir)}
        return subprocess.run([sys.executable, str(CMS_DIR / "jobs_healthcheck.py")], env=env, check=False).returncode

    def test_missing_heartbeat_is_unhealthy(self, tmp_path):
        assert self.run_jobs_check(tmp_path) == 1

    def test_fresh_heartbeat_is_healthy(self, tmp_path):
        (tmp_path / "state.json").write_text(json.dumps({"heartbeat": time.time(), "tasks": {"a": {"ok": True}}}))
        assert self.run_jobs_check(tmp_path) == 0

    def test_stale_heartbeat_is_unhealthy(self, tmp_path):
        (tmp_path / "state.json").write_text(json.dumps({"heartbeat": time.time() - 400, "tasks": {}}))
        assert self.run_jobs_check(tmp_path) == 1

    def test_failed_task_is_unhealthy(self, tmp_path):
        (tmp_path / "state.json").write_text(json.dumps({"heartbeat": time.time(), "tasks": {"a": {"ok": False}}}))
        assert self.run_jobs_check(tmp_path) == 1

    def test_heartbeat_file_roundtrip(self, db, tmp_path):
        JobState.objects.create(name="x", last_error_code="")
        jobs.write_heartbeat(tmp_path / "state.json")
        assert self.run_jobs_check(tmp_path) == 0
        JobState.objects.filter(name="x").update(last_error_code="Boom")
        jobs.write_heartbeat(tmp_path / "state.json")
        assert self.run_jobs_check(tmp_path) == 1


class TestRestoreAccess:
    """Break-glass procedure (README): restore an account from the container without the admin."""

    NEW_PASSWORD = "Nieuw-tijdelijk-wachtwoord-42"

    @pytest.fixture
    def locked_out_admin(self, admin_user):
        from axes.models import AccessAttempt
        from django_otp.plugins.otp_totp.models import TOTPDevice

        TOTPDevice.objects.create(user=admin_user, name="lost phone", confirmed=True)
        AccessAttempt.objects.create(username=admin_user.email, ip_address="203.0.113.9", failures_since_start=5)
        get_user_model().objects.filter(pk=admin_user.pk).update(is_active=False)
        return admin_user

    def run(self, *args, answers):
        out = io.StringIO()
        with patch("core.management.commands.restore_access.getpass", side_effect=answers):
            call_command("restore_access", *args, stdout=out)
        return out.getvalue()

    def test_resets_password_devices_and_block(self, locked_out_admin):
        from axes.models import AccessAttempt
        from django_otp.plugins.otp_totp.models import TOTPDevice

        output = self.run(" ADMIN@example.test ", answers=[self.NEW_PASSWORD, self.NEW_PASSWORD])
        user = get_user_model().objects.get(pk=locked_out_admin.pk)
        assert user.check_password(self.NEW_PASSWORD) and user.must_change_password and user.is_active
        assert not TOTPDevice.objects.filter(user=user).exists()
        assert not AccessAttempt.objects.exists()
        assert "1 two-factor device(s) removed" in output and self.NEW_PASSWORD not in output

    def test_keep_password_only_removes_devices(self, locked_out_admin):
        self.run(locked_out_admin.email, "--keep-password", answers=[])
        user = get_user_model().objects.get(pk=locked_out_admin.pk)
        assert user.check_password("correct horse battery") and not user.must_change_password

    @pytest.mark.parametrize(
        "answers", [["Nieuw-tijdelijk-wachtwoord-42", "iets anders"], ["kort", "kort"]], ids=["mismatch", "weak"]
    )
    def test_rejected_password_changes_nothing(self, locked_out_admin, answers):
        from django_otp.plugins.otp_totp.models import TOTPDevice

        with pytest.raises(CommandError, match="Nothing was changed|nothing was changed"):
            self.run(locked_out_admin.email, answers=answers)
        assert TOTPDevice.objects.filter(user=locked_out_admin).exists()
        assert get_user_model().objects.get(pk=locked_out_admin.pk).check_password("correct horse battery")

    def test_unknown_account(self, db):
        with pytest.raises(CommandError, match="No account"):
            self.run("nobody@example.test", answers=[])
