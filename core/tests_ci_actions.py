"""C8 : aucune action GitHub declaree en Node 20 dans les workflows ; seuils de CI inchanges."""

from __future__ import annotations

import re
from pathlib import Path

from django.test import SimpleTestCase

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"

# Premiere version majeure en Node 24 (runs.using verifie dans action.yml le 03/12/2026).
MINIMUM_MAJOR = {
    "actions/checkout": 5,
    "actions/setup-python": 6,
    "gitleaks/gitleaks-action": 3,
    "docker/setup-buildx-action": 4,
    "docker/login-action": 4,
    "docker/build-push-action": 7,
}


class Node24ActionsTests(SimpleTestCase):
    def test_every_javascript_action_runs_on_node24(self):
        seen = set()
        for path in sorted(WORKFLOWS.glob("*.yml")):
            for name, major in re.findall(r"uses:\s*([\w.-]+/[\w.-]+)@v(\d+)", path.read_text(encoding="utf-8")):
                if name in MINIMUM_MAJOR:
                    seen.add(name)
                    self.assertGreaterEqual(int(major), MINIMUM_MAJOR[name], f"{path.name} : {name}@v{major}")
        self.assertEqual(seen, set(MINIMUM_MAJOR))

    def test_ci_thresholds_unchanged(self):
        ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("--cov-fail-under=60", ci)
        self.assertIn("--fail-under=88", ci)
        self.assertIn("ruff check . --select E,F,W --ignore E501", ci)
