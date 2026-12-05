# Vercel deployment

The project uses Vercel's Django/Python runtime and the WSGI entrypoint
`api/index.py`, which exports Django's WSGI callable as `app`. Vercel installs
the dependencies in the root `requirements.txt` and runs `build.py` through the
build script in `pyproject.toml`; the script runs `collectstatic` with the
build-only settings enabled, then runs `migrate --noinput` when `DATABASE_URL`
is present. Static collection does not connect to the database. Deployments
must provide a valid production `DATABASE_URL` so migrations, including schema
changes such as the vote-user relationship, are applied before serving traffic.
The build then runs `createcachetable` so the rate-limit cache table exists
before the serverless function receives requests. The build never seeds demo
records.
Vercel's Django integration automatically runs `collectstatic` and serves
`STATIC_ROOT` from its CDN at `STATIC_URL`. WhiteNoise is also configured as
the Django staticfiles storage backend and middleware for local `vercel dev`;
the middleware is placed directly after `SecurityMiddleware`. Vercel documents
that production assets are served by its CDN, so WhiteNoise does not replace or
conflict with the deployment delivery path. The production Django 5
`STORAGES["staticfiles"]` backend creates compressed, manifest-versioned assets
during `collectstatic`; local debug mode uses compressed, non-manifest storage
so templates work before collection.
The existing `requires-python = ">=3.14"` is retained; Vercel's Python runtime
supports Python 3.14.

## Local Supabase setup

From the repository root, copy `.env.example` to `.env` and set `DATABASE_URL`
to the URI provided by Supabase Dashboard > Project Settings > Database. Use
the Session Pooler on port `5432` or Shared Pooler (Transaction mode) on port
`6543`; keep `sslmode=require`. Supabase's URI shows the pooler host, username,
and database name. Replace its password placeholder with your database password.
If the password contains URL-reserved characters, percent-encode the password
value (for example, generate it with Python's
`urllib.parse.quote(password, safe="")`) before putting it in the URI. Do not
paste the password into chat or commit `.env`.

The application reads `.env` from the project root when running `manage.py`;
process environment variables take precedence over values in `.env`. A missing
or invalid `DATABASE_URL` stops startup with a configuration error instead of
silently selecting SQLite. SQLite remains available only when explicitly
selected for local development by setting
`DATABASE_URL=sqlite:///db.sqlite3`; it is not allowed on Vercel.

Run `python manage.py check_supabase` to verify the configured Django backend,
pooler port, and TLS mode without printing credentials or connecting to the
database. This checks configuration only; it does not prove the password is
valid or that the network connection succeeds.

Configure these environment variables in Vercel:

- `SECRET_KEY`: a unique, private production key.
- `DEBUG=False`.
- `DATABASE_URL`: the Supabase PostgreSQL connection URL (SQLite storage is
  ephemeral on serverless instances and is only for local development).
- `ALLOWED_HOSTS`: include the production/custom domains when using a custom
  domain. The deployment defaults to Vercel's `.vercel.app` hosts.

Vercel supplies `VERCEL=1`. Only in that environment, the application trusts
the single IP in `x-vercel-forwarded-for`, which Vercel overwrites with the
requester's public IP. It ignores client-supplied `x-forwarded-for` and the
function's proxy `REMOTE_ADDR`; if the trusted header is missing or malformed,
vote submission fails closed. Local development uses `REMOTE_ADDR` and ignores
forwarding headers. The server-side same-IP/poll 24-hour vote check remains
authoritative regardless of browser cookies or local storage.

The Vercel build applies database migrations when `DATABASE_URL` is configured.
The `seed_demo_polls` command is for an explicitly selected local SQLite
database only; do not run it against production or from a build.
Never commit deployment secrets or `.env` files.
