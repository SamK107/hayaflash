"""Donnees : les boutiques restees sur l'ancien rouge par defaut (#E63946) passent au rouge de
marque #FF4D2E. Seule la valeur exacte change : une couleur choisie ne bouge pas. Sans retour
arriere utile (rien ne distingue ensuite une boutique reprise d'une boutique qui a choisi #FF4D2E)."""

from django.db import migrations

ANCIEN = "#E63946"
NOUVEAU = "#FF4D2E"


def reprendre(apps, schema_editor):
    apps.get_model("studio", "ShopBrandKit").objects.filter(primary_color=ANCIEN).update(primary_color=NOUVEAU)


class Migration(migrations.Migration):
    dependencies = [("studio", "0004_couleur_marque_par_defaut")]

    operations = [migrations.RunPython(reprendre, migrations.RunPython.noop)]
