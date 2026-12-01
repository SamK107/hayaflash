"""Migration de donnees : la seule ligne PlanConfig BUSINESS (SPEC_05 § 2.1).

10 000 FCFA, 31 jours, ventes illimitees, INACTIVE (D6). Aucune autre ligne
n'est lue ni modifiee ; une ligne BUSINESS deja presente n'est pas ecrasee.
Retour arriere : supprime la seule ligne BUSINESS. Valeurs figees ici.
RunPython accorde au feu vert du 2026-12-01 (regle d'arret b).
"""

from django.db import migrations


def seed(apps, schema_editor):
    apps.get_model("subscriptions", "PlanConfig").objects.get_or_create(
        plan="business",
        defaults={
            "price": 10000,
            "monthly_sales_limit": None,
            "duration_days": 31,
            "features": [],
            "is_active": False,
        },
    )


def unseed(apps, schema_editor):
    apps.get_model("subscriptions", "PlanConfig").objects.filter(plan="business").delete()


class Migration(migrations.Migration):
    dependencies = [("subscriptions", "0011_plan_business_choices")]

    operations = [migrations.RunPython(seed, unseed)]
