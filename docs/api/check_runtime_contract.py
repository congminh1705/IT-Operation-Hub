"""Check every implemented HTTP operation, not only the generated-client slice."""

import argparse
import copy
import json
from pathlib import Path

import generate_frontend_contract as client

METHODS = {"get", "post", "put", "patch", "delete", "options", "head"}


def reference_defaults(value):
    """Keep JSON Schema ref siblings significant without dropping their defaults."""
    if isinstance(value, list):
        return [reference_defaults(item) for item in value]
    if not isinstance(value, dict):
        return value
    value = {key: reference_defaults(item) for key, item in value.items()}
    siblings = set(value) - {"$ref"} - client.ANNOTATIONS
    if "$ref" in value and siblings:
        return {"allOf": [{"$ref": value["$ref"]}, {
            key: item for key, item in value.items() if key != "$ref"
        }]}
    return value


def compare(reviewed, runtime):
    reviewed = reference_defaults(reviewed)
    runtime = reference_defaults(runtime)
    operations = {}
    for path, methods in runtime["paths"].items():
        for method, operation in methods.items():
            if method in METHODS:
                key = (path.removeprefix("/api/v1"), method)
                if key in operations:
                    raise ValueError(f"Duplicate runtime operation: {key}")
                operations[key] = operation["operationId"]
    if not operations or len(set(operations.values())) != len(operations):
        raise ValueError("Runtime operation IDs must be nonempty and unique")
    required = {(path, method) for path, methods in reviewed["paths"].items()
                for method, operation in methods.items()
                if method in METHODS and operation.get("x-runtime-implemented")}
    if set(operations) != required:
        raise ValueError(f"Implemented operation inventory drift: "
                         f"missing={sorted(required - operations.keys())}, "
                         f"unexpected={sorted(operations.keys() - required)}")
    original = client.OPERATIONS
    try:
        client.OPERATIONS = operations
        expected, actual = client.contract(reviewed), client.contract(runtime)
    finally:
        client.OPERATIONS = original
    drift = [f"{name}.{part}" for name in expected for part in expected[name]
             if expected[name][part] != actual[name][part]]
    if drift:
        raise ValueError("OpenAPI contract drift: " + ", ".join(drift))
    return len(operations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("--prove-drift", action="store_true")
    args = parser.parse_args()
    try:
        reviewed = json.loads(client.DRAFT.read_text(encoding="utf-8"))
        runtime = json.loads(args.runtime.read_text(encoding="utf-8"))
        count = compare(reviewed, runtime)
        print(f"All {count} implemented operations match the reviewed contract.")
        if args.prove_drift:
            altered = copy.deepcopy(runtime)
            path = "/api/v1/teams" if "/api/v1/teams" in altered["paths"] else "/teams"
            altered["paths"][path]["get"]["parameters"] = []
            try:
                compare(reviewed, altered)
            except ValueError as error:
                print(f"Negative control rejected deliberately changed parameters: {error}")
            else:
                raise ValueError("Negative control incorrectly accepted contract drift")
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Full runtime boundary: {error}\n")


if __name__ == "__main__":
    main()
