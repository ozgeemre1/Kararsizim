from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from config.database_config import SUPPORTED_POSTGRES_PORTS, TLS_MODES


class Command(BaseCommand):
    help = "Check PostgreSQL, Supabase pooler port, and TLS configuration without connecting."

    def handle(self, *args, **options):
        database = connections["default"].settings_dict
        if database["ENGINE"] != "django.db.backends.postgresql":
            raise CommandError(
                "The configured database is not PostgreSQL. Set DATABASE_URL "
                "to a Supabase PostgreSQL connection string."
            )

        try:
            port = int(database["PORT"])
        except (TypeError, ValueError) as exc:
            raise CommandError(
                "The PostgreSQL pooler port is missing or invalid."
            ) from exc
        if port not in SUPPORTED_POSTGRES_PORTS:
            raise CommandError("Use Supabase pooler port 5432 or 6543.")

        sslmode = database.get("OPTIONS", {}).get("sslmode", "").lower()
        if sslmode not in TLS_MODES:
            raise CommandError(
                "TLS is not configured. Set sslmode=require (or verify-ca/verify-full)."
            )

        mode = "Session" if port == 5432 else "Shared/Transaction"
        self.stdout.write(
            self.style.SUCCESS(
                f"Supabase database configuration is valid: PostgreSQL, "
                f"port {port} ({mode} pooler), TLS sslmode={sslmode}. "
                "No network connection was attempted."
            )
        )
