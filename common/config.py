"""Configuration and credentials.

Reads config/pipeline.yaml and the service keys in .env. Paths in the configuration are
relative to the repository root, so the pipeline runs from any working directory.
"""

import os
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "config" / "pipeline.yaml"


@lru_cache(maxsize=None)
def load_config(path: Path = CONFIG_PATH) -> dict:
    """Return the pipeline configuration."""
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def repo_path(relative: str | Path) -> Path:
    """Resolve a path from the configuration against the repository root."""
    path = Path(relative)
    return path if path.is_absolute() else REPO_ROOT / path


def data_dir(*parts: str) -> Path:
    """Return a folder under the configured data directory."""
    return repo_path(load_config()["paths"]["data"]).joinpath(*parts)


def output_dir(*parts: str) -> Path:
    """Return a folder under the configured output directory."""
    return repo_path(load_config()["paths"]["outputs"]).joinpath(*parts)


def secret(name: str) -> str:
    """Return a credential from the environment or .env, or stop with a clear message."""
    load_dotenv(REPO_ROOT / ".env")
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is not set. Copy .env.example to .env and fill it in.")
    return value
