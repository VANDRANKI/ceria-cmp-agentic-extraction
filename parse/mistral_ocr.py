"""PDF to Markdown and figure images with Mistral OCR.

Mistral OCR 2503 converts each article to Markdown text and linked figure images, retaining
the available headings, equations, tables and captions.
"""

import base64
import re
from pathlib import Path

from common.config import secret
from common.services import call_model
from parse.captions import IMAGE_LINK

try:
    from mistralai import Mistral
except ImportError:
    from mistralai.client import Mistral

TABLE_LINK = re.compile(r"\[([^\]]*)\]\((tbl-[^)\s]+)\)")


def connect() -> Mistral:
    """Return a Mistral client authenticated with MISTRAL_API_KEY."""
    return Mistral(api_key=secret("MISTRAL_API_KEY"))


def ocr_pdf(client: Mistral, pdf: Path, model: str):
    """Run OCR on one PDF and return the provider response, images included."""
    encoded = base64.b64encode(pdf.read_bytes()).decode("ascii")
    document = {"type": "document_url", "document_url": f"data:application/pdf;base64,{encoded}"}
    return call_model(lambda: client.ocr.process(model=model, document=document, include_image_base64=True),
                      model, "parse.model")


def _page_markdown(page) -> str:
    """Page Markdown with any separately returned tables written back in place."""
    text = page.markdown or ""
    tables = {table.id: table.content for table in getattr(page, "tables", None) or []}
    if tables:
        text = TABLE_LINK.sub(lambda m: tables.get(m.group(2), m.group(0)), text)
    return text


def save_document(response, folder: Path, prefix: str = "") -> str:
    """Write the images to <folder>/images and return the document Markdown.

    Image links in the Markdown are rewritten to point at the saved files. The prefix keeps the
    images of a supplementary file apart from those of the article.
    """
    images = folder / "images"
    names = {}
    for page in response.pages:
        for image in page.images or []:
            if not image.image_base64:
                continue
            payload = image.image_base64.split(",", 1)[-1]
            images.mkdir(parents=True, exist_ok=True)
            (images / f"{prefix}{image.id}").write_bytes(base64.b64decode(payload))
            names[image.id] = f"images/{prefix}{image.id}"
    markdown = "\n\n".join(_page_markdown(page) for page in response.pages)
    return IMAGE_LINK.sub(lambda m: f"![{m.group(1)}]({names.get(m.group(2), m.group(2))})",
                          markdown)
