"""Base de test PostgreSQL : statistiques du planificateur stables.

Chaque test est annule, mais les pages ecrites restent. Quand l'autovacuum passe sur une telle
table sans pouvoir la tronquer (un autre test la lit), il enregistre ``reltuples = 0`` pour
plusieurs pages : le planificateur estime alors « 1 ligne » et choisit des parcours complets ou des
boucles imbriquees. Un test qui cree des milliers de lignes (jeu de demo Distrib) devient jusqu'a
trente fois plus lent, au hasard des passages de l'autovacuum.

Sur la base de TEST uniquement : autovacuum coupe table par table, et statistiques remises a
« jamais analysee » (le planificateur se fie alors a la taille reelle de la table).
"""

from __future__ import annotations


def stabilize_planner_stats(connection) -> int:
    """Retourne le nombre de tables traitees (0 hors PostgreSQL). Demande un superutilisateur."""
    if connection.vendor != "postgresql":
        return 0
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT c.oid::regclass::text FROM pg_class c "
            "WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace"
        )
        tables = [row[0] for row in cursor.fetchall()]
        for table in tables:  # nom deja echappe par ::regclass
            cursor.execute(f"ALTER TABLE {table} SET (autovacuum_enabled = false)")
        cursor.execute(
            "UPDATE pg_class SET reltuples = -1, relpages = 0 "
            "WHERE relkind IN ('r', 'i') AND relnamespace = 'public'::regnamespace"
        )
    return len(tables)
