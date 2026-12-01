"""Validate values against the local JSON Schema subset."""

import re

_TYPES = {
    "object": dict,
    "string": str,
    "integer": int,
    "boolean": bool,
    "null": type(None),
}


def _matches_type(value, kind):
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, _TYPES[kind])


def validate(schema, value) -> list[str]:
    """Return validation errors with paths to the fields that need correction."""
    errors = []
    _validate(schema, value, "$", errors)
    return errors


def _validate(schema, value, path, errors):
    types = schema.get("type")
    if isinstance(types, str):
        types = [types]
    if types is not None and not any(_matches_type(value, kind) for kind in types):
        errors.append(f"{path} must be {' or '.join(types)}.")
        return

    if "enum" in schema and not any(
        type(value) is type(choice) and value == choice for choice in schema["enum"]
    ):
        errors.append(f"{path} must be one of {schema['enum']!r}.")

    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}.{key} is required.")
        if schema.get("additionalProperties") is False and value.keys() - properties.keys():
            errors.append(f"{path} has unexpected fields. Use only {', '.join(properties)}.")
        for key, subschema in properties.items():
            if key in value:
                _validate(subschema, value[key], f"{path}.{key}", errors)

    if isinstance(value, str):
        if "pattern" in schema and re.fullmatch(schema["pattern"], value, re.ASCII) is None:
            errors.append(f"{path} must match {schema['pattern']}.")
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path} must contain at least {schema['minLength']} characters.")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path} must contain at most {schema['maxLength']} characters.")

    if _matches_type(value, "integer"):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path} must be at least {schema['minimum']}.")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path} must be at most {schema['maximum']}.")
