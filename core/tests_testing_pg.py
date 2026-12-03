"""Statistiques du planificateur PostgreSQL pendant les tests (duree de la CI).

L'autovacuum qui passe sur des tables remplies puis annulees par les tests peut enregistrer
« 0 ligne » pour une table de plusieurs pages ; le jeu de demo Distrib tombe alors sur de mauvais
plans (6 tests : 5 min ou 2 h 40 selon le run).
"""

from __future__ import annotations

import unittest

from django.db import connection
from django.test import SimpleTestCase, TestCase

from core.testing_pg import stabilize_planner_stats

IS_POSTGRES = connection.vendor == "postgresql"


class OtherDatabaseTests(SimpleTestCase):
    def test_does_nothing_outside_postgresql(self):
        class FakeConnection:
            vendor = "sqlite"

        self.assertEqual(stabilize_planner_stats(FakeConnection()), 0)


@unittest.skipUnless(IS_POSTGRES, "PostgreSQL uniquement")
class PostgresStatsTests(TestCase):
    def _fetch(self, sql):
        with connection.cursor() as cursor:
            cursor.execute(sql)
            return cursor.fetchone()

    def test_test_database_has_autovacuum_disabled(self):
        """Pose par conftest.py a la preparation de la base de test."""
        (options,) = self._fetch("SELECT reloptions FROM pg_class WHERE oid = 'orders_order'::regclass")
        self.assertIn("autovacuum_enabled=false", options or [])

    def test_empty_statistics_are_reset_to_never_analyzed(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE pg_class SET reltuples = 0, relpages = 59 WHERE oid = 'orders_order'::regclass"
            )
        self.assertGreater(stabilize_planner_stats(connection), 20)
        (reltuples,) = self._fetch("SELECT reltuples FROM pg_class WHERE oid = 'orders_order'::regclass")
        self.assertEqual(reltuples, -1)
