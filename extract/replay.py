"""Replay of stored agent replies.

Lets the Extract stage run without a model service, for the constructed example in
examples/constructed and for the tests. A prompt is recognized by the fixed text that opens
its template in prompts/, and the stored reply for that template is returned.
"""

import json
from pathlib import Path

from common.prompts import load_template


class ReplayClient:
    """A model client that answers each prompt with a stored reply."""

    model = "replay"

    def __init__(self, replies: dict[str, str | list[str]]):
        self.replies = {name: list(r) if isinstance(r, list) else r for name, r in replies.items()}
        self.prompts: list[tuple[str, str]] = []

    @classmethod
    def from_folder(cls, folder: Path) -> "ReplayClient":
        """Load <template name>.json files. A file {"replies": [...]} holds replies returned in
        turn, the last one repeated; any other content is the reply to every call."""
        replies = {}
        for path in sorted(folder.glob("*.json")):
            content = json.loads(path.read_text(encoding="utf-8"))
            replies[path.stem] = ([json.dumps(item, ensure_ascii=False) for item in content["replies"]]
                                  if isinstance(content, dict) and "replies" in content
                                  else json.dumps(content, ensure_ascii=False))
        return cls(replies)

    def generate(self, prompt: str, image: Path | None = None) -> str:
        for name, reply in self.replies.items():
            if prompt.startswith(load_template(name).split("{{")[0]):
                self.prompts.append((name, prompt))
                if isinstance(reply, list):
                    return reply.pop(0) if len(reply) > 1 else reply[0]
                return reply
        raise KeyError("no stored reply for this prompt")
