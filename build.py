import os
import subprocess
import sys
import traceback
from pathlib import Path


def main():
    project_root = Path(__file__).resolve().parent
    build_env = os.environ.copy()
    build_env["DJANGO_BUILD"] = "1"
    build_env["DATABASE_URL"] = ""
    try:
        subprocess.run(
            [
                sys.executable,
                str(project_root / "manage.py"),
                "collectstatic",
                "--noinput",
            ],
            cwd=project_root,
            env=build_env,
            check=True,
        )
        if os.environ.get("DATABASE_URL", "").strip():
            migration_env = os.environ.copy()
            migration_env.pop("DJANGO_BUILD", None)
            subprocess.run(
                [
                    sys.executable,
                    str(project_root / "manage.py"),
                    "migrate",
                    "--noinput",
                ],
                cwd=project_root,
                env=migration_env,
                check=True,
            )
            subprocess.run(
                [
                    sys.executable,
                    str(project_root / "manage.py"),
                    "createcachetable",
                ],
                cwd=project_root,
                env=migration_env,
                check=True,
            )
    except Exception:
        traceback.print_exc()
        raise


if __name__ == "__main__":
    main()
