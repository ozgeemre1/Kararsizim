import unittest

from config.database_config import validate_database_url


class ValidateDatabaseUrlTests(unittest.TestCase):
    def test_accepts_session_pooler_with_required_tls(self):
        validate_database_url(
            "postgresql://postgres.project:encoded-password@pooler.example:5432/"
            "postgres?sslmode=require",
            allow_sqlite=False,
        )

    def test_accepts_shared_pooler_with_stronger_tls(self):
        validate_database_url(
            "postgres://postgres.project:encoded-password@pooler.example:6543/"
            "postgres?sslmode=verify-full",
            allow_sqlite=False,
        )

    def test_missing_url_has_actionable_message(self):
        with self.assertRaisesRegex(ValueError, "project-root .env"):
            validate_database_url("", allow_sqlite=False)

    def test_rejects_unsupported_port(self):
        with self.assertRaisesRegex(ValueError, "port 5432.*6543"):
            validate_database_url(
                "postgresql://postgres.project:password@pooler.example:5433/"
                "postgres?sslmode=require",
                allow_sqlite=False,
            )

    def test_rejects_missing_tls(self):
        with self.assertRaisesRegex(ValueError, "sslmode=require"):
            validate_database_url(
                "postgresql://postgres.project:password@pooler.example:5432/postgres",
                allow_sqlite=False,
            )

    def test_rejects_sqlite_outside_local_development(self):
        with self.assertRaisesRegex(ValueError, "only allowed for local development"):
            validate_database_url("sqlite:///db.sqlite3", allow_sqlite=False)

    def test_allows_explicit_local_sqlite(self):
        validate_database_url("sqlite:///db.sqlite3", allow_sqlite=True)


if __name__ == "__main__":
    unittest.main()
