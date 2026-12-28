"""Deuxieme liste d'accroches, validee le 28/12 (docs/specs/LOT_F_SPEC.md § 9).

Migration de donnees separee du schema. Les fetes (« dates ») arrivent sans date :
elles ne sont proposees qu'une fois « Du » et « Au » saisis dans l'admin.
"""

from django.db import migrations

WOMEN = True

# (accroche, condition, types autorises, s'adresse a une femme)
HEADLINES = [
    ('Offres à saisir', 'always', (), False),
    ('Nouveautés du jour', 'manual', (), False),
    ('Arrivage tout frais', 'manual', (), False),
    ('Jour de fête', 'dates', (), False),
    ('Spécial Tabaski', 'dates', (), False),
    ('Spécial Ramadan', 'dates', (), False),
    ('Spécial Korité', 'dates', (), False),
    ('Spécial Maouloud', 'dates', (), False),
    ("Spécial fin d'année", 'dates', (), False),
    ("C'est la rentrée", 'dates', (), False),
    ('Sois la plus élégante', 'always', ('mode',), WOMEN),
    ('Tenues de cérémonie', 'always', ('mode',), False),
    ("Le wax à l'honneur", 'manual', ('mode',), False),
    ('Le bazin des grands jours', 'manual', ('mode',), False),
    ('Prêt-à-porter du moment', 'always', ('mode',), False),
    ('Ta tenue du vendredi', 'friday', ('mode',), False),
    ('Chic au quotidien', 'always', ('mode',), False),
    ('Look de mariage', 'manual', ('mode',), False),
    ('La classe avant tout', 'always', ('mode',), False),
    ('Ta paire du jour', 'always', ('chaussures',), False),
    ('Marche avec style', 'always', ('chaussures',), False),
    ('De la tête aux pieds', 'always', ('chaussures',), False),
    ('Ton pied mérite mieux', 'always', ('chaussures',), False),
    ('À chaque pas, du style', 'always', ('chaussures',), False),
    ("Brille jusqu'aux pieds", 'always', ('chaussures',), WOMEN),
    ('Pas à pas, la classe', 'always', ('chaussures',), False),
    ('Bien chaussé, bien vu', 'manual', ('chaussures',), False),
    ('Confort et élégance', 'always', ('chaussures',), False),
    ("Ta beauté d'abord", 'always', ('beaute',), False),
    ('Sens bon toute la journée', 'manual', ('beaute',), False),
    ('Peau douce, teint frais', 'manual', ('beaute',), False),
    ('Coin beauté du jour', 'always', ('beaute',), False),
    ('Reine de la soirée', 'always', ('beaute',), WOMEN),
    ('Ta routine beauté', 'always', ('beaute',), False),
    ('Offre-toi un soin', 'always', ('beaute',), False),
    ('Belle au naturel', 'always', ('beaute',), WOMEN),
    ('Un parfum, une présence', 'manual', ('beaute',), False),
    ('Le coin high-tech', 'always', ('electronique',), False),
    ('Du son pour la maison', 'manual', ('electronique',), False),
    ('Pratique au quotidien', 'always', ('electronique',), False),
    ("Équipe-toi aujourd'hui", 'always', ('electronique',), False),
    ('Le bon gadget', 'always', ('electronique',), False),
    ('Bonne affaire high-tech', 'always', ('electronique',), False),
    ('Toujours connecté', 'always', ('electronique',), False),
    ('La technologie à ta portée', 'always', ('electronique',), False),
    ('Simplifie-toi la vie', 'always', ('electronique',), False),
    ('Le marché à ta porte', 'always', ('alimentation',), False),
    ('Les saveurs du jour', 'always', ('alimentation',), False),
    ('Fait pour le bon plat', 'always', ('alimentation',), False),
    ('Le panier de la maison', 'always', ('alimentation',), False),
    ('Douceurs à partager', 'always', ('alimentation',), False),
    ('Spécial grande cuisine', 'manual', ('alimentation',), False),
    ('Prépare la fête', 'manual', ('alimentation',), False),
    ('Goûte et adopte', 'always', ('alimentation',), False),
    ('À table, en famille', 'always', ('alimentation',), False),
    ('Ta cuisine bien équipée', 'manual', ('maison',), False),
    ('Le salon se refait', 'manual', ('maison',), False),
    ('Utile à la maison', 'always', ('maison',), False),
    ('Une maison qui accueille', 'always', ('maison',), False),
    ('Spécial nouvelle mariée', 'manual', ('maison',), False),
    ('Range et respire', 'manual', ('maison',), False),
    ('Du neuf chez toi', 'manual', ('maison',), False),
    ('Les indispensables du foyer', 'always', ('maison',), False),
]


def seed(apps, schema_editor):
    headline = apps.get_model("flash_sales", "SaleHeadline")
    last = headline.objects.order_by("-position").values_list("position", flat=True).first() or 0
    for index, (text, condition, types, for_women) in enumerate(HEADLINES, start=1):
        headline.objects.get_or_create(
            text=text,
            defaults={
                "condition": condition,
                "for_women": for_women,
                "position": last + index * 10,
                **{f"for_{value}": True for value in types},
            },
        )


class Migration(migrations.Migration):
    dependencies = [("flash_sales", "0022_headline_dates")]

    # Retour arriere : rien a defaire (l'admin a pu modifier la liste).
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
