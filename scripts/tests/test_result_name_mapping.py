#!/usr/bin/env python3
"""Guard the source-to-catalog alias for the Texas 10:12 PM drawing.

This test deliberately parses the mapping as an AST literal: it does not
initialize Django, connect to a database, or process any real result.
"""
import ast
import json
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def normalize(value):
    value = unicodedata.normalize("NFD", str(value))
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Mn")
    return " ".join(value.casefold().split())


def load_name_mapping():
    path = ROOT / "sorteos/management/commands/load_results.py"
    module = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    assignment = next(
        node for node in module.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "MAPEO_NOMBRES"
            for target in node.targets
        )
    )
    mapping = ast.literal_eval(assignment.value)
    if not isinstance(mapping, dict):
        raise AssertionError("MAPEO_NOMBRES must be a dictionary")
    return mapping


def main():
    mapping = load_name_mapping()
    source = "Texas 10:12 PM"
    expected = "Texas 11 PM"
    actual = mapping.get(source)
    if actual != expected:
        raise SystemExit(
            f"ERROR: {source!r} maps to {actual!r}; expected {expected!r}"
        )

    fixture_path = ROOT / "sorteos/fixtures/sorteos.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    canonical_names = {
        normalize(item["fields"]["nombre"])
        for item in fixture
        if item.get("fields", {}).get("nombre")
    }
    if normalize(expected) not in canonical_names:
        raise SystemExit(
            f"ERROR: canonical target {expected!r} is absent from the versioned fixture"
        )

    if normalize(actual) == normalize("Texas 11 AM"):
        raise SystemExit("ERROR: Texas night results must not target the morning draw")

    print("OK: Texas 10:12 PM source results map to the fixture draw Texas 11 PM.")


if __name__ == "__main__":
    main()
