"""F-203 : l'image du site est toujours construite sur l'etage `runtime` du Dockerfile.

Sans `--target`, `docker build` prend le DERNIER etage, ici `studio` (rembg et modele).
"""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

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


class StudioStageRequirementsTests(SimpleTestCase):
    """F-229 : chaque fichier inclus par `-r` doit etre copie dans l'etage, a cote de celui qui l'inclut."""

    def test_studio_stage_copies_every_included_requirements_file(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        stage = re.split(r"(?m)^FROM\s+\S+\s+AS\s+studio\s*$", dockerfile)[1]
        stage = re.split(r"(?m)^FROM\s", stage)[0]
        # destination dans l'image -> fichier du depot
        copied = {PurePosixPath(dest): src for src, dest in re.findall(r"(?m)^COPY\s+(\S+\.txt)\s+(\S+)$", stage)}
        installed = [PurePosixPath(path) for path in re.findall(r"pip install\b.*?\s-r\s+(\S+)", stage)]
        self.assertTrue(installed)

        pending = list(installed)
        while pending:
            path = pending.pop()
            self.assertIn(path, copied, f"{path} n'est pas copie dans l'etage studio")
            content = (ROOT / copied[path]).read_text(encoding="utf-8")
            pending += [path.parent / name for name in re.findall(r"(?m)^-r\s+(\S+)", content)]
