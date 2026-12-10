"""Run manifest.

Each stage writes run_manifest_<stage>.json next to its outputs, with the
time in UTC, the Python and package versions, the configuration, and SHA-256 fingerprints of
the prompts, the schema and the rule tables. Each extraction file also records the models
and prompt fingerprints used for its paper.
"""

import hashlib
import platform
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

from common.config import CONFIG_PATH, REPO_ROOT, load_config
from common.io import write_json

PACKAGES = ("pandas", "numpy", "scipy", "plotly", "matplotlib", "seaborn", "pydantic", "PyYAML",
            "pyzotero", "requests", "mistralai", "google-genai", "openai", "python-dotenv")


def fingerprint(path: Path) -> str:
    """SHA-256 of a text file with LF line endings, so the value does not depend on the platform."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def prompt_fingerprints() -> dict[str, str]:
    """SHA-256 of every prompt template."""
    return {path.stem: fingerprint(path) for path in sorted((REPO_ROOT / "prompts").glob("*.txt"))}


def _package_versions() -> dict[str, str]:
    versions = {}
    for name in PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = "not installed"
    return versions


def shown_path(path: Path) -> str:
    """A path relative to the repository when it lies inside it, so no local folder is recorded."""
    try:
        return Path(path).resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return Path(path).name


def write_manifest(folder: Path, stage: str, **details) -> Path:
    """Write the manifest of one stage run into its output folder."""
    manifest = {
        "stage": stage,
        "run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "packages": _package_versions(),
        "config_sha256": fingerprint(CONFIG_PATH),
        "config": load_config(),
        "prompts_sha256": prompt_fingerprints(),
        "schema_sha256": fingerprint(REPO_ROOT / "schema" / "sample_record.schema.json"),
        "rules_sha256": {path.name: fingerprint(path) for path in sorted((REPO_ROOT / "rules").iterdir())},
        **details,
    }
    path = folder / f"run_manifest_{stage}.json"
    write_json(path, manifest)
    return path
