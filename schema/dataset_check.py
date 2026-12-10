"""Check dataset files against the dataset schemas.

    python -m schema.dataset_check --samples samples.json [--papers papers.json]

The schemas in schema/dataset/ describe samples.json and papers.json, as shared with the
paper and as written by the Structure stage. This module checks the
JSON Schema keywords those schemas use (type, enum, minimum, maximum, minLength, maxLength,
pattern, required, properties, additionalProperties and items), so no further package is needed.
"""

import argparse
import re
import sys
from pathlib import Path

from common.io import read_json

DATASET_SCHEMA_DIR = Path(__file__).resolve().parent / "dataset"
TYPES = {
    "string": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "null": lambda v: v is None,
}


def check(instance, schema: dict, where: str = "$") -> list[str]:
    """Return one message per violation of the schema."""
    errors = []
    types = schema.get("type")
    if types is not None:
        types = [types] if isinstance(types, str) else types
        if not any(TYPES[name](instance) for name in types):
            return [f"{where}: expected {' or '.join(types)}, found {type(instance).__name__}"]
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{where}: {instance!r} is not one of {schema['enum']}")
    if TYPES["number"](instance):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{where}: {instance} is below {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{where}: {instance} is above {schema['maximum']}")
    if isinstance(instance, str):
        if len(instance) < schema.get("minLength", 0) or len(instance) > schema.get("maxLength", len(instance)):
            errors.append(f"{where}: length {len(instance)} is outside the allowed length")
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errors.append(f"{where}: {instance!r} does not match {schema['pattern']}")
    if isinstance(instance, dict):
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in instance:
                errors.append(f"{where}: missing {key}")
        for key, value in instance.items():
            if key in properties:
                errors += check(value, properties[key], f"{where}.{key}")
            elif schema.get("additionalProperties") is False:
                errors.append(f"{where}: unexpected key {key}")
    if isinstance(instance, list) and "items" in schema:
        for index, item in enumerate(instance):
            errors += check(item, schema["items"], f"{where}[{index}]")
    return errors


def check_file(records: list[dict], schema_name: str, key: str) -> list[str]:
    """Check every record of a dataset file against one schema of schema/dataset/."""
    schema = read_json(DATASET_SCHEMA_DIR / schema_name)
    errors = []
    for record in records:
        errors += check(record, schema, f"{record.get(key, '?')}")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description="Check dataset files against the dataset schemas")
    parser.add_argument("--samples", type=Path, required=True)
    parser.add_argument("--papers", type=Path, default=None)
    args = parser.parse_args()
    errors = check_file(read_json(args.samples), "samples.schema.json", "sample_id")
    if args.papers:
        errors += check_file(read_json(args.papers), "papers.schema.json", "paper_id")
    for message in errors[:50]:
        print(message)
    print(f"{len(errors)} violations")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
