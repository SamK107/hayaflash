"""Familles et types de depart.

Aller : cree les familles de depart absentes (reperees par leur code), avec leurs
types ; une famille deja presente n'est pas touchee. Retour : supprime les
familles portant un code de depart, **avec leurs reglages et les types ajoutes
par l'admin dans ces familles** ; les familles creees par l'admin restent.
"""

from django.db import migrations

from products import catalog_defaults


def seed(apps, schema_editor):
    Family = apps.get_model("products", "ProductFamily")
    Type = apps.get_model("products", "ProductType")
    existing = set(Family.objects.values_list("code", flat=True))
    for position, row in enumerate(catalog_defaults.FAMILIES, start=1):
        code, name, icon, for_whom, colors, types = row
        if code in existing:
            continue
        family = Family.objects.create(
            code=code, name=name, icon=icon, for_whom=for_whom, colors=colors,
            position=position * 10,
        )
        Type.objects.bulk_create(
            Type(
                family=family, code=t_name, name=t_name, plural=plural, icon=t_icon,
                sizes=sizes, for_whom=t_whom, colors=t_colors, position=i * 10,
            )
            for i, (t_name, plural, t_icon, sizes, t_whom, t_colors) in enumerate(types, start=1)
        )


def unseed(apps, schema_editor):
    Family = apps.get_model("products", "ProductFamily")
    codes = [row[0] for row in catalog_defaults.FAMILIES]
    Family.objects.filter(code__in=codes).delete()  # les types suivent (CASCADE)


class Migration(migrations.Migration):
    dependencies = [("products", "0014_productfamily_producttype")]
    operations = [migrations.RunPython(seed, unseed)]
