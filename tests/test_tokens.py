"""v0.3.3: one design spec (design/tokens.json) → the panel's CSS."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
TOKENS = json.loads((ROOT / "design" / "tokens.json").read_text(encoding="utf-8"))
CSS = (ROOT / "custom_components/laundry_hub/frontend/tokens.css").read_text(
    encoding="utf-8"
)
PANEL_CSS = (ROOT / "custom_components/laundry_hub/frontend/panel.css").read_text(
    encoding="utf-8"
)


def _generator():
    spec = importlib.util.spec_from_file_location(
        "gen_tokens", ROOT / "script" / "gen_tokens.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_tokens_css_is_generated_from_tokens_json() -> None:
    gen = _generator()
    assert gen.render(TOKENS) == CSS  # run script/gen_tokens.py after editing
    assert gen.main(["--check"]) == 0
    assert "GENERATED from design/tokens.json" in CSS


def test_palette_matches_the_ios_app() -> None:
    # LaundryUI/Tokens.swift in the iOS app (light, dark).
    ios = {
        "accent": ("#1f6f8b", "#41859d"),
        "accent-pressed": ("#155468", "#6aa3b7"),
        "accent-tint": ("#e2eff3", "#1d3640"),
        "surface": ("#f3f7f8", "#111618"),
        "border": ("#dce6e9", "#2c3a3f"),
        "border-strong": ("#c5d6db", "#3d5058"),
        "card": ("#ffffff", "#1a2124"),
        "ink": ("#1c1b19", "#ecedee"),
        "muted": ("#5c5953", "#a3a7a9"),
        "ok": ("#2e7d4f", "#5db07f"),
        "warn": ("#9a6412", "#e0a64a"),
        "problem": ("#b3261e", "#f2867f"),
        "warn-tint": ("#fbefd9", "#3a2c13"),
    }
    for key, (light, dark) in ios.items():
        assert TOKENS["color"]["light"][key] == light, key
        assert TOKENS["color"]["dark"][key] == dark, key
    assert TOKENS["space"] == {"1": 4, "2": 8, "3": 12, "4": 16, "5": 24, "6": 32}
    assert TOKENS["radius"]["control"] == 12 and TOKENS["radius"]["card"] == 16
    assert TOKENS["touch"] == 44


def test_every_token_reaches_the_css_and_dark_mode_overrides_colours() -> None:
    light, dark = CSS.split(":host([dark])")
    for key in TOKENS["color"]["light"]:
        assert re.search(rf"--(hub|lh)-{key}: ", light), key
        assert re.search(rf"--(hub|lh)-{key}: ", dark), key
    for key in TOKENS["state"]["light"]:
        assert f"--lh-state-{key}:" in light and f"--lh-state-{key}:" in dark
    for group, prefix in (
        ("space", "space"),
        ("radius", "radius"),
        ("shadow", "shadow"),
    ):
        for key in TOKENS[group]:
            assert f"--hub-{prefix}-{key}:" in light
    # The default look is the shared palette; HA's theme only with follow-ha.
    default = light.split(":host([follow-ha])")[0]
    assert "--primary-color" not in default and "--card-background-color" not in default
    assert ":host([follow-ha])" in CSS and "var(--primary-color" in CSS


def test_icon_map_has_both_platforms_for_every_icon() -> None:
    icons = {k: v for k, v in TOKENS["icons"].items() if not k.startswith("$")}
    for name in ("home", "closet", "scan", "add", "settings"):
        assert name in icons
    for name, pair in icons.items():
        assert pair["mdi"].startswith("mdi:"), name
        assert pair["sf"] and " " not in pair["sf"], name
    # The tab bar uses the app's symbols.
    assert icons["closet"]["sf"] == "square.grid.2x2"
    assert icons["scan"]["sf"] == "wave.3.right"
    assert icons["settings"]["sf"] == "gearshape"


def test_panel_css_uses_only_defined_tokens() -> None:
    defined = set(re.findall(r"(--(?:hub|lh|app)-[\w-]+):", CSS))
    used = set(re.findall(r"var\((--(?:hub|lh|app)-[\w-]+)", PANEL_CSS))
    assert used <= defined, sorted(used - defined)
