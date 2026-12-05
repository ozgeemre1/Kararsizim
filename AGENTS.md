# Project guidance

Use `docs/karars_z_m_proje_dok_man (1).md` as the source of truth for requirements and roadmap details.

- Keep Python at `>=3.14` and use Django 5.x. Use SQLite by default for local development; configure Supabase PostgreSQL only through environment variables. Never commit credentials.
- Build the frontend with plain HTML, CSS, and vanilla JavaScript; do not introduce frontend frameworks.
- Implement only the roadmap phase explicitly requested, one phase at a time. Do not add models, authentication, poll creation, voting, deployment, or other later-phase work ahead of authorization.
- Preserve the specification's security, validation, and privacy rules when implementing the relevant phase. Keep excluded social features out of scope.
