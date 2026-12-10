"""Record-level views shared by the evaluation and the analyses.

A sample record can hold several process steps, each with its own temperature and time.

reaction_temperature, reaction_time
    The step whose operation matches the synthesis route; when no step carries it, the first
    step that reports the quantity and is not a recovery step (washing, separation, drying or
    milling). A calcination temperature is therefore not assigned to a preceding precipitation,
    and a drying temperature never stands for the synthesis.

route_temperature
    Figure 4: only the temperature of the route's own step (hydrothermal, solvothermal or
    autoclave treatment for hydrothermal records, calcination for calcination records), and
    never a temperature assumed for room temperature.

A step's operation is its process term, or, when the term is outside the step vocabulary and
the process is empty, the original wording kept in source_expressions.
"""

import re

from common.rules import plain_text, term_key
from schema.paths import populated

ROUTE_OPERATION = {
    "precipitation": "precipitation",
    "coprecipitation": "precipitation",
    "hydrothermal": "hydrothermal",
    "solvothermal": "solvothermal",
    "calcination": "calcination",
    "sol-gel": "sol-gel",
}
ROUTE_STEPS = {
    "hydrothermal": {"hydrothermal", "solvothermal", "autoclave"},
    "solvothermal": {"hydrothermal", "solvothermal", "autoclave"},
    "calcination": {"calcination"},
    "precipitation": {"precipitation"},
    "coprecipitation": {"precipitation", "coprecipitation"},
    "sol-gel": {"sol-gel", "sol gel"},
}
RECOVERY_STEPS = {"washing", "centrifugation", "filtration", "drying", "milling"}
UNDOPED_TEXT = re.compile(r"\bundoped\b|\b(plain|pure|bare)[\s_-]*(ceo2|ceria|cerium oxide)\b|"
                          r"\b(ceo2|ceria)[\s_-]*(plain|pure|bare|undoped)\b")


def record_id(record: dict) -> str:
    """Identifier of a record: paper_id/sample_id."""
    return record.get("record_id") or f"{record.get('paper_id')}/{record.get('sample_id')}"


def _expression(record: dict, path: str) -> dict:
    return (record.get("source_expressions") or {}).get(path) or {}


def step_operation(record: dict, index: int) -> str:
    """Operation of a process step, in lower case."""
    step = (record.get("process_steps") or [])[index]
    operation = step.get("process") or _expression(record, f"process_steps[{index}].process").get("original")
    return term_key(operation) if operation else ""


def _has(step: dict, field: str) -> bool:
    quantity = step.get(field)
    return isinstance(quantity, dict) and quantity.get("value") is not None


def reaction_step(record: dict, field: str) -> dict | None:
    """Return the process step that carries the reaction value of field ("temperature" or "time")."""
    steps = record.get("process_steps") or []
    route = ROUTE_STEPS.get(record.get("synthesis_method"), set())
    for index, step in enumerate(steps):
        if isinstance(step, dict) and step_operation(record, index) in route and _has(step, field):
            return step
    # No step carries the route operation: the first non-recovery step reporting the quantity.
    for index, step in enumerate(steps):
        if isinstance(step, dict) and step_operation(record, index) not in RECOVERY_STEPS \
                and _has(step, field):
            return step
    return None


def reaction_temperature(record: dict) -> dict | None:
    """Return the reaction temperature as {"value", "unit"}, or None."""
    step = reaction_step(record, "temperature")
    return step["temperature"] if step else None


def reaction_time(record: dict) -> dict | None:
    """Return the reaction time as {"value", "unit"}, or None."""
    step = reaction_step(record, "time")
    return step["time"] if step else None


def route_temperature(record: dict, route: str) -> float | None:
    """Return the °C temperature of the route's own step, never an assumed room temperature."""
    for index, step in enumerate(record.get("process_steps") or []):
        if not isinstance(step, dict) or step_operation(record, index) not in ROUTE_STEPS[route]:
            continue
        temperature = step.get("temperature") or {}
        kind = _expression(record, f"process_steps[{index}].temperature").get("kind") or ""
        assumed = "assumed" in kind.split("+")
        if temperature.get("value") is not None and temperature.get("unit") == "°C" and not assumed:
            return float(temperature["value"])
    return None


def _texts(node) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [text for value in node.values() for text in _texts(value)]
    if isinstance(node, list):
        return [text for value in node for text in _texts(value)]
    return []


def doping_status(record: dict) -> str | None:
    """Derived doping status: doped when a dopant element is recorded, undoped when the
    record describes plain, undoped, pure or bare CeO2, and None otherwise. An empty dopant
    field alone is not read as undoped."""
    if populated(record, "dopant_element"):
        return "doped"
    if any(UNDOPED_TEXT.search(plain_text(text).casefold()) for text in _texts(record)):
        return "undoped"
    return None


VIEWS = {"reaction_temperature": reaction_temperature, "reaction_time": reaction_time}
