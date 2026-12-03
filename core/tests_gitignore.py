"""C7 : les copies de secrets (.env.*) et les dossiers parasites de staging sont ignores."""

from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("git"), "git absent")
class GitignoreTests(SimpleTestCase):
    def _ignored(self, path: str) -> bool:
        # --no-index : la regle seule, que le fichier soit suivi ou non.
        res = subprocess.run(
            ["git", "-c", "core.excludesFile=", "check-ignore", "--no-index", "-q", path],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertIn(res.returncode, (0, 1), res.stderr)
        return res.returncode == 0

    def test_env_copies_are_ignored(self):
        for path in (".env", ".env.prod", ".env.bak", ".env.staging.2026-12-02", "infra/.env.prod"):
            self.assertTrue(self._ignored(path), path)

    def test_env_example_stays_tracked(self):
        self.assertFalse(self._ignored(".env.example"))

    def test_stray_staging_folders_are_ignored(self):
        for path in ("app:/x", "results:/x", "transport:/x"):
            self.assertTrue(self._ignored(path), path)
