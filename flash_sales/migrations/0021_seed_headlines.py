"""Liste de depart des accroches (docs/specs/LOT_F_SPEC.md § 4 et § 8.3).

Migration de donnees separee du schema. L'admin regle ensuite la liste.
"""

from django.db import migrations

WOMEN = True

# (accroche, condition, types autorises, s'adresse a une femme)
HEADLINES = [
    ("À ne pas rater", "always", (), False),
    ("Choisis pour toi", "always", (), False),
    ("Fais-toi plaisir", "always", (), False),
    ("La vente de ce soir", "tonight", (), False),
    ("Les bonnes affaires du matin", "morning", (), False),
    ("Spécial week-end", "weekend", (), False),
    ("Prix en baisse", "struck_price", (), False),
    ("Nouvel arrivage", "manual", (), False),
    ("Déstockage", "manual", (), False),
    ("Habille-toi comme une reine", "always", ("mode",), WOMEN),
    ("Prête pour la fête", "always", ("mode", "chaussures", "beaute"), WOMEN),
    ("Ton style du jour", "always", ("mode",), False),
    ("Trouve ta paire", "always", ("chaussures",), False),
    ("Du style à tes pieds", "always", ("chaussures",), False),
    ("Prends soin de toi", "always", ("beaute",), False),
    ("Brille comme jamais", "always", ("beaute",), False),
    ("Les bons appareils", "always", ("electronique",), False),
    ("Reste branché", "always", ("electronique",), False),
    ("Remplis ta cuisine", "always", ("alimentation",), False),
    ("Pour la famille", "always", ("alimentation",), False),
    ("Embellis ta maison", "always", ("maison",), False),
    ("Pour ton intérieur", "always", ("maison",), False),
]


def seed(apps, schema_editor):
    headline = apps.get_model("flash_sales", "SaleHeadline")
    for index, (text, condition, types, for_women) in enumerate(HEADLINES, start=1):
        headline.objects.get_or_create(
            text=text,
            defaults={
                "condition": condition,
                "for_women": for_women,
                "position": index * 10,
                **{f"for_{value}": True for value in types},
            },
        )


class Migration(migrations.Migration):
    dependencies = [("flash_sales", "0020_saleheadline")]

    # Retour arriere : la table disparait avec 0020, rien a defaire ici.
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
