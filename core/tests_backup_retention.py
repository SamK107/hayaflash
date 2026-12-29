"""Incident du 28/12 (staging) : deux déploiements le même jour.

La rétention ne garde que la dernière sauvegarde de chaque jour : le second déploiement a
supprimé la sauvegarde prise avant le premier, donc la copie de la base d'avant les
migrations. Une sauvegarde « avant déploiement » doit rester BACKUP_KEEP_PREDEPLOY_DAYS
jours (14 par défaut), quel que soit le nombre de sauvegardes suivantes.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from django.test import SimpleTestCase

from core.tests_smoke_script import find_usable_bash

ROOT = Path(__file__).resolve().parents[1]
BACKUP = ROOT / "infra" / "scripts" / "backup.sh"
DEPLOY = ROOT / "infra" / "scripts" / "deploy_vps.sh"
BASH = find_usable_bash()
NO_BASH = "aucun bash utilisable (Git Bash ou HF_TEST_BASH) ; le lanceur WSL ne convient pas"

FAKE_DOCKER = """#!/bin/sh
case "$*" in
  *" config") echo "name: hayaflash" ;;
  *"ps --status running"*) printf 'db\\nweb\\n' ;;
  *"pg_dump"*) echo "dump" ;;
  *"pg_restore"*) cat > /dev/null ;;
  *"tar czf"*) cd "$FAKE_APP" && tar czf - media ;;
  *) exit 1 ;;
esac
"""


def _posix(path: Path) -> str:
    """C:/x -> /c/x : GNU tar prend « C: » pour un nom d'hôte."""
    p = path.as_posix()
    return f"/{p[0].lower()}{p[2:]}" if p[1:2] == ":" else p


class BackupRetentionTests(SimpleTestCase):
    """backup.sh réel, avec un faux `docker`."""

    def setUp(self):
        if BASH is None:
            self.skipTest(NO_BASH)
        self.tmp = Path(tempfile.mkdtemp(prefix="hf-bk-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for sub in ("bin", "stack", "app/media", "backups/hayaflash"):
            (self.tmp / sub).mkdir(parents=True)
        self.root = self.tmp / "backups" / "hayaflash"
        (self.tmp / "stack" / "docker-compose.production.yml").write_text("services: {}\n")
        (self.tmp / "stack" / ".env").write_text("X=1\n")
        fake = self.tmp / "bin" / "docker"
        fake.write_bytes(FAKE_DOCKER.encode())
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)

    def existing(self, days_ago: int, hhmm: str = "0000", *, predeploy: bool = False) -> Path:
        day = datetime.now(timezone.utc) - timedelta(days=days_ago)
        folder = self.root / f"{day:%Y-%m-%d}_{hhmm}"
        folder.mkdir()
        info = "project=hayaflash\n" + ("avant_deploiement=1\n" if predeploy else "")
        (folder / "backup.info").write_bytes(info.encode())
        (folder / "SHA256SUMS").write_bytes(b"x\n")
        return folder

    def backup(self, *args: str, **env_extra: str) -> list[Path]:
        env = {
            **os.environ,
            "PATH": f"{self.tmp / 'bin'}{os.pathsep}{os.environ['PATH']}",
            "FAKE_APP": (self.tmp / "app").as_posix(),
            "BACKUP_ROOT": _posix(self.root),
            "BACKUP_REMOTE": "",
            **env_extra,
        }
        before = set(self.root.iterdir())
        res = subprocess.run(
            [BASH, BACKUP.as_posix(), (self.tmp / "stack").as_posix(), *args],
            capture_output=True, text=True, encoding="utf-8", env=env,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return [p for p in set(self.root.iterdir()) - before if p.is_dir()]

    def info(self, folder: Path) -> str:
        return (folder / "backup.info").read_text(encoding="utf-8")

    def test_la_sauvegarde_avant_deploiement_est_marquee(self):
        (new,) = self.backup("--avant-deploiement")
        self.assertIn("avant_deploiement=1", self.info(new).splitlines())

    def test_la_sauvegarde_ordinaire_n_est_pas_marquee(self):
        (new,) = self.backup()
        self.assertNotIn("avant_deploiement", self.info(new))

    def test_un_second_deploiement_garde_la_sauvegarde_du_premier(self):
        first = self.existing(0, predeploy=True)
        self.backup("--avant-deploiement")
        self.assertTrue(first.exists())

    def test_la_sauvegarde_ordinaire_du_meme_jour_reste_purgee(self):
        ordinary = self.existing(0)
        self.backup()
        self.assertFalse(ordinary.exists())

    def test_au_dela_du_delai_la_marque_ne_protege_plus(self):
        recent = self.existing(13, predeploy=True)
        old = self.existing(15, predeploy=True)
        self.backup(BACKUP_KEEP_DAILY="1", BACKUP_KEEP_WEEKLY="0")
        self.assertTrue(recent.exists())
        self.assertFalse(old.exists())


class DeployMarksItsBackupTests(SimpleTestCase):
    def test_le_deploiement_demande_une_sauvegarde_marquee(self):
        code = DEPLOY.read_text(encoding="utf-8")
        self.assertIn('backup.sh" "$STACK_DIR" --avant-deploiement ||', code)
