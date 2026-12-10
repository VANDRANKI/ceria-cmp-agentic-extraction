"""Write the JSON Schema files of the paper metadata and the sample record.

The sample record schema is the {{SCHEMA}} given to the extraction agents.
Run after editing schema/field_inventory.yaml:

    python -m schema.export
"""

import json
from pathlib import Path

from schema.models import PaperMetadata, SampleRecord

SCHEMA_DIR = Path(__file__).resolve().parent
SCHEMA_FILES = {
    "paper_metadata.schema.json": PaperMetadata,
    "sample_record.schema.json": SampleRecord,
}


def schema_text(model) -> str:
    """Return the JSON Schema of a model as indented text."""
    schema = {"$schema": "https://json-schema.org/draft/2020-12/schema",
              **model.model_json_schema()}
    return json.dumps(schema, ensure_ascii=False, indent=2) + "\n"


def main() -> None:
    for name, model in SCHEMA_FILES.items():
        (SCHEMA_DIR / name).write_text(schema_text(model), encoding="utf-8", newline="\n")
        print(f"wrote schema/{name}")


if __name__ == "__main__":
    main()
