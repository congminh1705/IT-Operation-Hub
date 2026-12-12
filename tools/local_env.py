"""Initialize only missing local settings. Never echo secrets or overwrite a chosen value."""

import re
import secrets
from pathlib import Path

src = Path(__file__).resolve().parents[1] / "src"


def initialize(folder: str, target: str) -> None:
    path = src / folder / target
    template = path.with_name(".env.example").read_text(encoding="utf-8")
    current = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    additions = []
    for key, value in re.findall(r"^([A-Z_0-9]+)=(.*)$", template, re.MULTILINE):
        if re.search(rf"^\s*(?:export\s+)?{key}\s*=", current, re.MULTILINE):
            continue
        if key in {"ITOH_LOCAL_DB_PASSWORD", "ITOH_LOCAL_PASSWORD"}:
            value = secrets.token_hex(18)
        additions.append(f"{key}={value}")
    if additions:
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            if current and not current.endswith("\n"):
                stream.write("\n")
            stream.write("\n".join(additions) + "\n")


if __name__ == "__main__":
    initialize("backend", ".env")
    initialize("frontend", ".env.local")
