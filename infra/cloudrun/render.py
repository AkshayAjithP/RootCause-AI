#!/usr/bin/env python3
"""Render and validate Cloud Run service YAML templates from environment variables."""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from string import Template

_PLACEHOLDER_RE = re.compile(r"\$\{([A-Z0-9_]+)\}")
_DNS_LABEL_RE = re.compile(r"^[a-z][a-z0-9-]{0,62}$")


def _validate_inputs(placeholders: set[str], values: dict[str, str]) -> None:
    missing = sorted(name for name in placeholders if not values.get(name, "").strip())
    if missing:
        raise ValueError(f"Missing required template variables: {', '.join(missing)}")

    if "SERVICE_NAME" in placeholders and not _DNS_LABEL_RE.match(values["SERVICE_NAME"]):
        raise ValueError(
            "SERVICE_NAME must be a lowercase DNS label matching ^[a-z][a-z0-9-]{0,62}$."
        )
    if "ENVIRONMENT" in placeholders and values["ENVIRONMENT"] not in ("staging", "production"):
        raise ValueError("ENVIRONMENT must be 'staging' or 'production'.")
    if "ENABLE_DOCS" in placeholders and values["ENABLE_DOCS"] not in ("true", "false"):
        raise ValueError("ENABLE_DOCS must be 'true' or 'false'.")
    if "COOKIE_SAMESITE" in placeholders and values["COOKIE_SAMESITE"] not in (
        "none",
        "lax",
        "strict",
    ):
        raise ValueError("COOKIE_SAMESITE must be 'none', 'lax', or 'strict'.")
    if "FRONTEND_ORIGIN" in placeholders and not values["FRONTEND_ORIGIN"].startswith("https://"):
        raise ValueError("FRONTEND_ORIGIN must start with 'https://' in staging/production.")
    if "BACKEND_ORIGIN" in placeholders and not values["BACKEND_ORIGIN"].startswith("https://"):
        raise ValueError("BACKEND_ORIGIN must start with 'https://' in staging/production.")


def _validate_rendered_yaml(rendered: str) -> None:
    if _PLACEHOLDER_RE.search(rendered):
        raise ValueError("Rendered YAML still contains unresolved ${...} placeholders.")

    try:
        import yaml
    except ImportError:
        return

    doc = yaml.safe_load(rendered)
    if not isinstance(doc, dict) or doc.get("kind") != "Service":
        raise ValueError("Rendered YAML must be a Knative Service manifest.")

    containers = doc["spec"]["template"]["spec"]["containers"]
    container = containers[0]
    for env_item in container.get("env", []):
        if "value" in env_item and not isinstance(env_item["value"], str):
            raise ValueError(
                f"Cloud Run env '{env_item.get('name')}' value must be a YAML string."
            )
    if not isinstance(container["ports"][0]["containerPort"], int):
        raise ValueError("containerPort must be a YAML integer.")


def render_template(template_path: Path, output_path: Path | None) -> str:
    raw = template_path.read_text(encoding="utf-8")
    placeholders = set(_PLACEHOLDER_RE.findall(raw))
    values = {name: os.environ.get(name, "").strip() for name in placeholders}
    _validate_inputs(placeholders, values)

    rendered = Template(raw).substitute(values)
    _validate_rendered_yaml(rendered)

    if output_path is not None:
        output_path.write_text(rendered, encoding="utf-8")
    return rendered


def main() -> int:
    parser = argparse.ArgumentParser(description="Render Cloud Run YAML templates.")
    parser.add_argument("template", type=Path, help="Path to the service YAML template.")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Optional output file.")
    args = parser.parse_args()

    try:
        rendered = render_template(args.template, args.output)
    except Exception as exc:
        print(f"Template render error: {exc}", file=sys.stderr)
        return 1

    if args.output is None:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
