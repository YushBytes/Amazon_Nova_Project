"""The frontend's generated API types must match the API (ADR 0003).

Fails when a Pydantic model changes without regenerating
frontend/lib/api/schema.d.ts. The frontend type check then proves its runtime
Zod schemas agree with that file, which closes the chain from backend model
to browser validation.

The converter is deliberately small: it translates the JSON Schema shapes this
API actually emits and RAISES on anything else, so a new kind of model fails
here instead of producing a plausible but wrong type.
"""

import pytest

import export_api_types
from export_api_types import UnsupportedSchema, _interface, _ts


def test_generated_frontend_types_are_current():
    assert export_api_types.TARGET.exists(), "run: python backend/export_api_types.py"
    committed = export_api_types.TARGET.read_text(encoding="utf-8")
    assert committed == export_api_types.generate(), (
        "frontend/lib/api/schema.d.ts is stale; run: python backend/export_api_types.py"
    )


def test_generation_is_deterministic():
    assert export_api_types.generate() == export_api_types.generate()


@pytest.mark.parametrize("schema,expected", [
    ({"type": "string", "title": "Name", "maxLength": 120}, "string"),
    ({"type": "integer", "minimum": 1}, "number"),
    ({"type": "boolean"}, "boolean"),
    ({"type": "string", "format": "date-time"}, "string"),
    ({"anyOf": [{"type": "string", "format": "date-time"}, {"type": "null"}]}, "string | null"),
    ({"type": "string", "enum": ["active", "archived"]}, '"active" | "archived"'),
    ({"type": "array", "items": {"$ref": "#/components/schemas/ProjectResponse"}}, "Array<ProjectResponse>"),
    ({"type": "object", "additionalProperties": {"type": "integer"}}, "Record<string, number>"),
    ({"type": "object"}, "Record<string, unknown>"),
    ({"type": "string", "contentMediaType": "application/octet-stream"}, "Blob"),
    ({}, "unknown"),  # JSON Schema's "any value"
    ({"anyOf": [{"$ref": "#/components/schemas/A"}, {"$ref": "#/components/schemas/A"}]}, "A"),
])
def test_supported_shapes(schema, expected):
    assert _ts(schema) == expected


@pytest.mark.parametrize("schema", [
    {"allOf": [{"$ref": "#/components/schemas/A"}]},
    {"oneOf": [{"type": "string"}, {"type": "integer"}]},
    {"const": "x"},
    {"type": "string", "enum": [1, 2]},
    {"type": "object", "properties": {"inline": {"type": "string"}}},
    {"$ref": "https://example.com/schema.json"},
    {"type": "array"},
    {"type": "object", "additionalProperties": False},
    {"type": "string", "discriminator": {"propertyName": "kind"}},
])
def test_unsupported_shapes_fail_loudly(schema):
    with pytest.raises(UnsupportedSchema):
        _ts(schema)


def test_object_models_keep_required_and_optional_fields():
    text = _interface("Example", {
        "type": "object",
        "additionalProperties": False,
        "required": ["id", "archived_at"],
        "properties": {
            "id": {"type": "string"},
            "archived_at": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            "note": {"type": "string"},
        },
    })
    assert text == (
        "export interface Example {\n"
        "  id: string;\n"
        "  archived_at: string | null;\n"
        "  note?: string;\n"
        "}"
    )


def test_a_model_with_an_unsupported_field_names_it():
    with pytest.raises(UnsupportedSchema, match=r"Example\.bad"):
        _interface("Example", {"type": "object", "properties": {"bad": {"oneOf": []}}})


def test_models_with_open_extra_fields_are_refused():
    with pytest.raises(UnsupportedSchema):
        _interface("Open", {"type": "object", "additionalProperties": True, "properties": {}})


def test_the_phase2_contracts_have_their_exact_types():
    text = export_api_types.generate()
    assert '  lifecycle: "active" | "archived";' in text
    assert "  archived_at: string | null;" in text
    assert "  items: Array<ProjectResponse>;" in text
    assert "  user: AccountResponse;" in text
    assert "  name?: string | null;" in text  # ProjectUpdate: optional and nullable
