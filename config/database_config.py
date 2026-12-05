from urllib.parse import parse_qs, urlsplit


POSTGRES_SCHEMES = {"postgres", "postgresql"}
SUPPORTED_POSTGRES_PORTS = {5432, 6543}
TLS_MODES = {"require", "verify-ca", "verify-full"}


def validate_database_url(database_url, *, allow_sqlite):
    """Validate database URL details needed for safe local Supabase setup."""
    if not database_url:
        raise ValueError(
            "DATABASE_URL is missing. Copy .env.example to the project-root .env "
            "and set the Supabase connection string, or explicitly use "
            "DATABASE_URL=sqlite:///db.sqlite3 for local SQLite development."
        )

    try:
        parsed = urlsplit(database_url)
        port = parsed.port
    except ValueError as exc:
        raise ValueError(
            "DATABASE_URL is malformed. Check the Supabase connection string "
            "and URL-encode special characters in the password."
        ) from exc

    if parsed.scheme == "sqlite":
        if allow_sqlite and parsed.path:
            return
        raise ValueError(
            "SQLite requires a database path and is only allowed for local development."
        )

    if parsed.scheme not in POSTGRES_SCHEMES:
        raise ValueError(
            "DATABASE_URL must use the postgresql:// or postgres:// scheme."
        )
    if parsed.fragment:
        raise ValueError(
            "DATABASE_URL is malformed. URL-encode special characters in the password."
        )
    if not parsed.hostname or not parsed.username or not parsed.password:
        raise ValueError(
            "DATABASE_URL must include the PostgreSQL host, username, and password."
        )
    if not parsed.path.strip("/"):
        raise ValueError("DATABASE_URL must include the PostgreSQL database name.")
    if port not in SUPPORTED_POSTGRES_PORTS:
        raise ValueError(
            "DATABASE_URL must use Supabase pooler port 5432 (Session mode) "
            "or 6543 (Shared/Transaction mode)."
        )

    sslmodes = parse_qs(parsed.query).get("sslmode", [])
    if len(sslmodes) != 1 or sslmodes[0].lower() not in TLS_MODES:
        raise ValueError(
            "DATABASE_URL must set sslmode=require (or the stronger "
            "verify-ca/verify-full mode)."
        )
