"""Generate the panel's tokens.css from design/tokens.json (v0.3.3).

    python script/gen_tokens.py          # write the file
    python script/gen_tokens.py --check  # exit 1 if it's out of date (CI)

The CSS variable names are the ones the panel already uses (``--hub-*`` for
structure, ``--lh-*`` for the Laundry palette mapped onto ``--app-*``). The
default look is the shared Linen & Teal palette; ``follow-ha`` switches the
accent and surfaces to the Home Assistant theme.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "design" / "tokens.json"
TARGET = ROOT / "custom_components" / "laundry_hub" / "frontend" / "tokens.css"

# Palette keys that are shared neutrals/status (--hub-*); the rest are --lh-*.
SHARED = ("ink", "muted", "ground", "ok", "warn", "problem", "warn-tint")
APP = ("accent", "accent-pressed", "accent-tint", "surface", "border",
       "border-strong", "on-accent", "card")  # fmt: skip


def _colors(palette: dict[str, str], states: dict[str, str]) -> list[str]:
    lines = []
    for key, value in palette.items():
        prefix = "--hub-" if key in SHARED else "--lh-"
        lines.append(f"  {prefix}{key}: {value};")
    lines.extend(f"  --lh-state-{key}: {value};" for key, value in states.items())
    return lines


def render(tokens: dict) -> str:
    """The CSS text for ``tokens``."""
    light = tokens["color"]["light"]
    dark = tokens["color"]["dark"]
    states = {k: v for k, v in tokens["state"].items() if not k.startswith("$")}
    type_ = tokens["type"]
    out = [
        "/*",
        f" * Hub design tokens v{tokens['version']}: {tokens['name']}.",
        " * GENERATED from design/tokens.json by script/gen_tokens.py: do not edit.",
        " * Structure tokens (--hub-*) are shared by every Hub app; the Laundry",
        " * palette (--lh-*) is mapped onto --app-*. The default look is the shared",
        " * palette; [follow-ha] uses the Home Assistant theme instead.",
        " */",
        ":host,",
        ":root {",
        f"  --hub-font: {type_['font']};",
    ]
    out += [f"  --hub-text-{k}: {v}px;" for k, v in type_.items() if k != "font"]
    out += [f"  --hub-space-{k}: {v}px;" for k, v in tokens["space"].items()]
    out += [f"  --hub-radius-{k}: {v}px;" for k, v in tokens["radius"].items()]
    out += [f"  --hub-shadow-{k}: {v};" for k, v in tokens["shadow"].items()]
    out.append(f"  --hub-touch: {tokens['touch']}px;")
    out += _colors(light, states["light"])
    out += [f"  --app-{k}: var(--lh-{k});" for k in APP]
    out += [
        "  --hub-card: var(--app-card);",
        "  --hub-text: var(--hub-ink);",
        "  --hub-text-muted: var(--hub-muted);",
        "  --hub-divider: var(--app-border);",
        "  --hub-page: var(--app-surface);",
        "}",
        "",
        "/* Dark mode: the same hues, accent lightened ~15 %. */",
        ":host([dark]) {",
    ]
    out += _colors(dark, states["dark"])
    out += [
        "}",
        "",
        "/* Optional: follow the Home Assistant theme (accent and surfaces). */",
        ":host([follow-ha]) {",
        "  --app-accent: var(--primary-color, var(--lh-accent));",
        "  --app-accent-pressed: var(--dark-primary-color, "
        "var(--primary-color, var(--lh-accent-pressed)));",
        "  --hub-card: var(--card-background-color, var(--app-card));",
        "  --hub-text: var(--primary-text-color, var(--hub-ink));",
        "  --hub-text-muted: var(--secondary-text-color, var(--hub-muted));",
        "  --hub-divider: var(--divider-color, var(--app-border));",
        "  --hub-page: var(--primary-background-color, var(--app-surface));",
        "}",
        "",
    ]
    return "\n".join(out)


def main(argv: list[str]) -> int:
    """Write tokens.css, or with --check report whether it's current."""
    css = render(json.loads(SOURCE.read_text(encoding="utf-8")))
    if "--check" in argv:
        if TARGET.read_text(encoding="utf-8") != css:
            print(
                f"{TARGET.relative_to(ROOT)} is out of date: run script/gen_tokens.py"
            )
            return 1
        print("tokens.css is up to date")
        return 0
    TARGET.write_text(css, encoding="utf-8")
    print(f"wrote {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
