"""Recherche d'un bash utilisable par les tests (jamais le lanceur WSL de System32)."""

from __future__ import annotations

from unittest import mock

from django.test import SimpleTestCase

from core import tests_smoke_script
from core.tests_smoke_script import find_usable_bash

WSL_LAUNCHER = r"C:\WINDOWS\system32\bash.exe"


class FindUsableBashTests(SimpleTestCase):
    def test_wsl_launcher_alone_is_not_usable(self):
        with mock.patch.object(tests_smoke_script.shutil, "which", return_value=WSL_LAUNCHER), \
                mock.patch.object(tests_smoke_script.Path, "exists", return_value=False):
            self.assertIsNone(find_usable_bash())

    def test_ordinary_bash_is_used(self):
        with mock.patch.object(tests_smoke_script.shutil, "which", return_value="/usr/bin/bash"):
            self.assertEqual(find_usable_bash(), "/usr/bin/bash")

    def test_nginx_tests_use_the_same_lookup(self):
        from core import tests_deploy_nginx_recreate

        self.assertEqual(tests_deploy_nginx_recreate.BASH, find_usable_bash())
