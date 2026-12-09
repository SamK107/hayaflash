"""Migration de donnees : une photo principale par produit et un ordre 0, 1, 2…

La principale est la photo deja affichee (plus petit `order`, puis plus ancienne).
Aucun fichier n'est touche. Retour arriere : retire les marques `is_primary`.
"""

from django.db import migrations


def forwards(apps, schema_editor):
    ProductMedia = apps.get_model("products", "ProductMedia")
    current, position, has_primary, changed = None, 0, False, []
    for media in ProductMedia.objects.order_by("product_id", "order", "id").iterator():
        if media.product_id != current:
            current, position, has_primary = media.product_id, 0, False
        media.order = position
        media.is_primary = (
            not has_primary and media.media_type == "image" and bool(media.file)
        )
        has_primary = has_primary or media.is_primary
        position += 1
        changed.append(media)
    ProductMedia.objects.bulk_update(changed, ["order", "is_primary"], batch_size=500)


def backwards(apps, schema_editor):
    apps.get_model("products", "ProductMedia").objects.update(is_primary=False)


class Migration(migrations.Migration):
    dependencies = [("products", "0012_productmedia_role_principale")]

    operations = [migrations.RunPython(forwards, backwards)]
