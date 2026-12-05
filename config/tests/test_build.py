import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import build


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class BuildScriptTests(unittest.TestCase):
    def test_runs_collectstatic_with_build_flag(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("build.subprocess.run") as run,
        ):
            build.main()

        args, kwargs = run.call_args
        self.assertEqual(
            args[0],
            [
                sys.executable,
                str(PROJECT_ROOT / "manage.py"),
                "collectstatic",
                "--noinput",
            ],
        )
        self.assertEqual(kwargs["cwd"], PROJECT_ROOT)
        self.assertEqual(kwargs["env"]["DJANGO_BUILD"], "1")
        self.assertEqual(kwargs["env"]["DATABASE_URL"], "")
        self.assertTrue(kwargs["check"])
        run.assert_called_once()

    def test_runs_migrations_after_collectstatic_when_database_url_is_set(self):
        with (
            patch.dict(
                os.environ,
                {"DATABASE_URL": "postgresql://example/db", "DJANGO_BUILD": "1"},
                clear=True,
            ),
            patch("build.subprocess.run") as run,
        ):
            build.main()

        self.assertEqual(run.call_count, 3)
        static_args, static_kwargs = run.call_args_list[0]
        self.assertEqual(static_args[0][-2:], ["collectstatic", "--noinput"])
        self.assertEqual(static_kwargs["env"]["DJANGO_BUILD"], "1")
        self.assertEqual(static_kwargs["env"]["DATABASE_URL"], "")

        migrate_args, migrate_kwargs = run.call_args_list[1]
        self.assertEqual(migrate_args[0][-2:], ["migrate", "--noinput"])
        self.assertNotIn("DJANGO_BUILD", migrate_kwargs["env"])
        self.assertEqual(
            migrate_kwargs["env"]["DATABASE_URL"],
            "postgresql://example/db",
        )
        self.assertTrue(migrate_kwargs["check"])

        cache_args, cache_kwargs = run.call_args_list[2]
        self.assertEqual(cache_args[0][-1], "createcachetable")
        self.assertNotIn("DJANGO_BUILD", cache_kwargs["env"])
        self.assertEqual(
            cache_kwargs["env"]["DATABASE_URL"],
            "postgresql://example/db",
        )
        self.assertTrue(cache_kwargs["check"])

    def test_prints_traceback_and_reraises_build_errors(self):
        failure = subprocess.CalledProcessError(1, ["manage.py", "collectstatic"])
        with (
            patch("build.subprocess.run", side_effect=failure),
            patch("build.traceback.print_exc") as print_exc,
            self.assertRaises(subprocess.CalledProcessError),
        ):
            build.main()

        print_exc.assert_called_once_with()


class BuildSettingsTests(unittest.TestCase):
    def run_isolated_settings(self, script, *, secret_key=None):
        env = os.environ.copy()
        for key in ("DJANGO_BUILD", "DEBUG", "DATABASE_URL", "SECRET_KEY", "VERCEL"):
            env.pop(key, None)
        env["VERCEL"] = "1"
        if secret_key is not None:
            env["SECRET_KEY"] = secret_key

        return subprocess.run(
            [sys.executable, "-c", script],
            cwd=PROJECT_ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_collectstatic_uses_build_only_fallbacks_without_database_access(self):
        script = """
import environ
environ.Env.read_env = lambda *args, **kwargs: None
import os
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"

import django
django.setup()

from django.conf import settings
from django.core.management import call_command
from django.db import connections

assert settings.SECRET_KEY == "django-insecure-build-only-not-for-runtime"
assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.sqlite3"
assert settings.DATABASES["default"]["NAME"] == ":memory:"
assert settings.MIDDLEWARE[0] == "django.middleware.security.SecurityMiddleware"
assert settings.MIDDLEWARE[1] == "whitenoise.middleware.WhiteNoiseMiddleware"
assert settings.STORAGES["staticfiles"]["BACKEND"] == (
    "whitenoise.storage.CompressedManifestStaticFilesStorage"
)
connections["default"].ensure_connection = lambda: (_ for _ in ()).throw(
    AssertionError("collectstatic must not connect to the database")
)
settings.STATIC_ROOT = __import__("sys").argv[1]
call_command("collectstatic", interactive=False, verbosity=0)
"""
        env = os.environ.copy()
        for key in ("DJANGO_BUILD", "DEBUG", "DATABASE_URL", "SECRET_KEY", "VERCEL"):
            env.pop(key, None)
        env.update({"DJANGO_BUILD": "1", "VERCEL": "1"})

        with tempfile.TemporaryDirectory() as static_root:
            result = subprocess.run(
                [sys.executable, "-c", script, static_root],
                cwd=PROJECT_ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_vercel_runtime_requires_secret_key(self):
        result = self.run_isolated_settings(
            """
import environ
environ.Env.read_env = lambda *args, **kwargs: None
from django.core.exceptions import ImproperlyConfigured
try:
    import config.settings
except ImproperlyConfigured as exc:
    assert str(exc) == "Set SECRET_KEY when DEBUG is disabled."
else:
    raise AssertionError("runtime accepted a missing SECRET_KEY")
"""
        )

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_vercel_runtime_requires_database_url(self):
        result = self.run_isolated_settings(
            """
import environ
environ.Env.read_env = lambda *args, **kwargs: None
from django.core.exceptions import ImproperlyConfigured
try:
    import config.settings
except ImproperlyConfigured as exc:
    assert "DATABASE_URL is missing" in str(exc)
else:
    raise AssertionError("runtime accepted a missing DATABASE_URL")
""",
            secret_key="test-only-secret",
        )

        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
