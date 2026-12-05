"""Reprise de l'origine : seules les boutiques ayant un parrainage « lien » ou « code ».

Les autres restent « unknown » : rien n'est deviné. Retour arrière sans effet (le
champ disparaît avec 0010).
"""

from django.db import migrations

ORIGIN_BY_SOURCE = {"link": "partner_link", "code": "partner_code"}


def backfill(apps, schema_editor):
    SellerProfile = apps.get_model("accounts", "SellerProfile")
    Referral = apps.get_model("partners", "Referral")
    db = schema_editor.connection.alias
    for source, origin in ORIGIN_BY_SOURCE.items():
        sellers = Referral.objects.using(db).filter(source=source, seller__isnull=False).values("seller_id")
        SellerProfile.objects.using(db).filter(pk__in=sellers, signup_origin="unknown").update(signup_origin=origin)


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0010_sellerprofile_signup_origin"),
        # 0001 suffit (Referral.seller et .source) : dependre d'une migration plus
        # recente lierait accounts au retour arriere de partners.
        ("partners", "0001_initial"),
    ]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
