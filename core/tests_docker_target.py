"""F-203 : l'image du site est toujours construite sur l'etage `runtime` du Dockerfile.

Sans `--target`, `docker build` prend le DERNIER etage, ici `studio` (rembg et modele).
"""

from __future__ import annotations

import re
from pathlib import Path

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[1]


class SiteImageTargetTests(SimpleTestCase):
    def test_vps_script_builds_the_runtime_stage(self):
        script = (ROOT / "infra" / "scripts" / "deploy_vps.sh").read_text(encoding="utf-8")
        builds = re.findall(r"^\s*(?:run\s+)?docker build\b.*$", script, re.MULTILINE)
        self.assertTrue(builds)
        for line in builds:
            self.assertIn("--target runtime", line)

    def test_ci_builds_the_runtime_stage(self):
        workflow = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
        step = workflow.split("docker/build-push-action@", 1)[1].split("\n  # ", 1)[0]
        self.assertRegex(step, r"(?m)^\s+target: runtime$")

    def test_default_stage_is_the_site(self):
        # Le script deja present sur le serveur est celui qui construit la nouvelle version :
        # sans `--target`, le dernier etage doit donc rester celui du site.
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        stages = re.findall(r"(?m)^FROM\s+(\S+)(?:\s+AS\s+(\S+))?", dockerfile)
        self.assertEqual(stages[-1], ("runtime", "site"))
