"""Prompt templates.

The templates in prompts/ are the screening, extraction and checking prompts, word for word
as printed in the paper. Placeholders are written {{NAME}} and are replaced literally, so JSON
braces in the templates are left untouched.
"""

import re
from functools import lru_cache

from common.config import REPO_ROOT

PROMPT_DIR = REPO_ROOT / "prompts"
PLACEHOLDER = re.compile(r"\{\{([A-Z_]+)\}\}")


@lru_cache(maxsize=None)
def load_template(name: str) -> str:
    """Return the text of prompts/<name>.txt."""
    return (PROMPT_DIR / f"{name}.txt").read_text(encoding="utf-8")


def placeholders(template: str) -> set[str]:
    """Return the placeholder names used in a template."""
    return set(PLACEHOLDER.findall(template))


def render(name: str, **values: str) -> str:
    """Fill every placeholder of a template. Missing or unknown names raise an error."""
    template = load_template(name)
    expected = placeholders(template)
    if set(values) != expected:
        raise ValueError(f"{name}: expected {sorted(expected)}, got {sorted(values)}")
    return PLACEHOLDER.sub(lambda match: values[match.group(1)], template)
