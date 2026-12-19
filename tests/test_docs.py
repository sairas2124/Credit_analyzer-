"""Every number in README.md, MODEL_CARD.md and docs/monitoring.md is generated from reports/ or the
config (src/render_docs.py). Fails when a template holds a hand-typed figure, or a rendered document
is stale."""
from __future__ import annotations

import re

import pytest

from src.render_docs import OUT, PAT, TPL, render

# hand-typed figures: decimals like 0.71 / 3.5%, percentages, counts with thousands separators
FIGURE = re.compile(r"(?<![\w.\-/])(\d+\.\d+%?|\d+%|\d{1,3}(,\d{3})+)(?![\w.\-])")
ALLOWED = {"3.12"}          # Python version in the quick start


@pytest.mark.parametrize("name", list(OUT))
def test_template_has_no_hand_typed_figures(name):
    text = PAT.sub("", (TPL / name).read_text())
    found = {m.group(0) for m in FIGURE.finditer(text)} - ALLOWED
    assert not found, f"{name}: hand-typed figures {sorted(found)}; use a placeholder"


def test_rendered_documents_are_current():
    for path, text in render().items():
        assert path.read_text() == text, f"{path.name} is stale: run make report"
