"""Create a local venv once and start the isolated PostgreSQL instance."""

import argparse
import hashlib
import os
import subprocess
import sys
import venv
from pathlib import Path


def prepare(workshop=False, database="research_lab"):
    root = Path(__file__).resolve().parent
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Use py -3.12 prepare.py on Windows or python3.12 prepare.py on Linux.")
    env = root / ".venv"
    py = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not py.exists():
        venv.create(env, with_pip=True)
    version = env / "postgresmcp.requirements"
    digest = hashlib.sha256((root / "requirements.txt").read_bytes()).hexdigest()
    if not version.is_file() or version.read_text().strip() != digest:
        subprocess.run([py, "-m", "pip", "install", "-r", "requirements.txt"], cwd=root, check=True)
        subprocess.run([py, "-m", "pip", "check"], cwd=root, check=True)
        version.write_text(digest)
    home = Path(os.environ.get("PGMCP_HOME", root / ".local")).resolve()
    command = "start" if (home / "db.json").exists() else "setup"
    subprocess.run([py, "manage.py", command], cwd=root, check=True)
    if workshop:
        subprocess.run([py, "workshop.py", "prepare", "--database", database], cwd=root, check=True)
    else:
        print("Ready. Open a second terminal or run the VS Code server task.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workshop", action="store_true", help="Prepare and test the 30-minute demo")
    parser.add_argument("--database", default="research_lab")
    args = parser.parse_args()
    prepare(args.workshop, args.database)
