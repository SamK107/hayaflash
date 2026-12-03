"""Fixtures pytest communes a toute la suite."""

from __future__ import annotations

import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def _clear_cache():
    """Vide le cache (LocMem en test) avant chaque test.

    Les compteurs de limite de debit (core/services/rate_limit.py), les
    verrous OTP et les caches de pages vivent dans le cache : sans ce vidage,
    des tests qui postent sur /login/ ou /register/ depuis la meme IP de
    test (127.0.0.1) se genent selon l'ordre d'execution.
    """
    cache.clear()
    yield


@pytest.fixture(scope="session")
def django_db_setup(django_db_setup, django_db_blocker):
    """PostgreSQL : statistiques du planificateur stables pendant toute la suite (core/testing_pg.py)."""
    from django.db import connections

    from core.testing_pg import stabilize_planner_stats

    with django_db_blocker.unblock():
        for alias in connections:
            stabilize_planner_stats(connections[alias])
