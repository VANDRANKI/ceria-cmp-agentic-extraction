"""Caption linking and modality detection for parsed articles.

Each figure image is paired with its caption.
The caption is the first paragraph after the image that starts with a figure label, or the
paragraph just before it when the caption is printed above the figure. The figure agent
receives the image together with this caption.
"""

import re

IMAGE_LINK = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
CAPTION_START = re.compile(r"^[\s*_>#]*(fig(ure)?s?\.?|scheme)\s*S?\d+", re.IGNORECASE)
TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$", re.MULTILINE)
SUPPLEMENT_HEADING = re.compile(r"^#+\s*.*(supporting information|supplementary)",
                                re.IGNORECASE | re.MULTILINE)
LOOKAHEAD_PARAGRAPHS = 4


def _paragraphs(markdown: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", markdown) if p.strip()]


def _clean(caption: str) -> str:
    return re.sub(r"\s+", " ", caption.replace("**", "").replace("__", "")).strip()


def link_captions(markdown: str) -> list[dict]:
    """Return one entry per image link: the image path, its caption and the figure label."""
    paragraphs = _paragraphs(markdown)
    figures = []
    for index, paragraph in enumerate(paragraphs):
        for match in IMAGE_LINK.finditer(paragraph):
            caption = ""
            remainder = IMAGE_LINK.sub("", paragraph).strip()
            candidates = [remainder] if remainder else []
            candidates += paragraphs[index + 1:index + 1 + LOOKAHEAD_PARAGRAPHS]
            for candidate in candidates:
                if IMAGE_LINK.search(candidate):
                    break
                if CAPTION_START.match(candidate):
                    caption = candidate
                    break
            if not caption and index > 0 and CAPTION_START.match(paragraphs[index - 1]):
                caption = paragraphs[index - 1]
            label = CAPTION_START.match(caption)
            figures.append({"image": match.group(2), "caption": _clean(caption),
                            "label": _clean(label.group(0)) if label else ""})
    return figures


def modalities(markdown: str, figures: list[dict]) -> list[str]:
    """Return the modalities (text, table, figure, ...) detected in the parsed article."""
    found = ["text"] if markdown.strip() else []
    if TABLE_RULE.search(markdown):
        found.append("table")
    if figures:
        found.append("figure")
    if SUPPLEMENT_HEADING.search(markdown):
        found.append("supplement")
    return found
