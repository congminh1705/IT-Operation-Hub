"""Expand model-local definitions before embedding a schema in OpenAPI."""

from typing import Any

from pydantic import BaseModel


def inline_model_schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    definitions = schema.pop("$defs", {})

    def expand(value: Any) -> Any:
        if isinstance(value, list):
            return [expand(item) for item in value]
        if not isinstance(value, dict):
            return value
        reference = value.get("$ref")
        if reference is not None:
            if not reference.startswith("#/$defs/"):
                raise ValueError("Expected model-local schema reference")
            resolved = expand(definitions[reference.rsplit("/", 1)[1]])
            return {**resolved, **{key: expand(item) for key, item in value.items()
                                  if key != "$ref"}}
        return {key: expand(item) for key, item in value.items()}

    result: dict[str, Any] = expand(schema)
    return result
