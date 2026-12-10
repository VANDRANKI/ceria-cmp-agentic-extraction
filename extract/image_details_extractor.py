"""Figure agent, image_details_extractor.

The agent receives one figure image with its caption and returns the values visible in the
image as JSON with keys of its own choosing. The open keys are mapped to the field inventory
downstream (extract/merge.py and rules/key_aliases.yaml).
"""

from pathlib import Path

from common.llm import ModelClient, parse_json
from common.prompts import render


def image_details_extractor(client: ModelClient, image: Path, caption: str) -> dict:
    """Run the figure pass over one image and return its JSON object ({} when empty)."""
    prompt = render("image_details_extractor", FIGURE_CAPTION=caption or "")
    reply = parse_json(client.generate(prompt, image=image))
    return reply if isinstance(reply, dict) else {"values": reply}
