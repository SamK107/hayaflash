"""Lot A : inventaire avant activation, en LECTURE SEULE (docs/specs/LOT_A_SPEC.md §5).

Liste les periodes d'essai enregistrees et les lignes deja confirmees avec une commission que
le nouveau bareme ne calculerait pas ainsi. Aucune ecriture, aucun nom ni telephone de cliente.
`is_house_shop` n'a pas d'historique : la liste reflete le marquage actuel des boutiques.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.utils import timezone

from distrib.models import DistribSettlement, Distributor
from distrib.services.commission import is_house_line, scale_amount


def pilot_dates() -> list[dict]:
    today = timezone.localdate()
    return [
        {
            "id": d.pk,
            "name": d.business_name,
            "date": d.pilot_until,
            "state": "en cours" if d.pilot_until >= today else "passée",
        }
        for d in Distributor.objects.filter(pilot_until__isnull=False).order_by("pk")
    ]


def concerned_settled_lines() -> list[dict]:
    lines = (
        DistribSettlement.objects.filter(
            status=DistribSettlement.Status.PAID_CONFIRMED, commission_amount__gt=0
        )
        .select_related("distributor", "imported_product__product__owner")
        .order_by("distributor_id", "pk")
    )
    rows = []
    for line in lines:
        house = is_house_line(line)
        if not house and line.sale_amount >= line.distributor.commission_small_threshold:
            continue
        new_amount = 0 if house else scale_amount(line.distributor, line.sale_amount, small_rule=True)
        if not house and new_amount == line.commission_amount:
            continue
        owner = line.imported_product.product.owner  # nullable (produit orphelin)
        rows.append(
            {
                "line": line.pk,
                "distributor": line.distributor.business_name,
                "seller_code": owner.seller_code if owner else "inconnue",
                "house": house,
                "date": timezone.localtime(line.paid_confirmed_at).date() if line.paid_confirmed_at else None,
                "sale": line.sale_amount,
                "recorded": line.commission_amount,
                "new_amount": new_amount,
                "billable": line.commission_billable,
            }
        )
    return rows


class Command(BaseCommand):
    help = "Lot A : périodes d'essai et lignes réglées concernées par le nouveau barème (lecture seule)."

    def handle(self, *args, **options) -> None:
        dates = pilot_dates()
        self.stdout.write(f"Périodes d'essai enregistrées : {len(dates)}")
        for row in dates:
            self.stdout.write(
                f"  grossiste {row['id']} · {row['name']} · {row['date']:%d/%m/%Y} · {row['state']}"
            )
        lines = concerned_settled_lines()
        self.stdout.write(f"Lignes réglées concernées : {len(lines)}")
        for row in lines:
            day = f"{row['date']:%d/%m/%Y}" if row["date"] else "date inconnue"
            self.stdout.write(
                f"  ligne {row['line']} · {row['distributor']} · boutique {row['seller_code']}"
                f"{' (maison)' if row['house'] else ''} · {day} · vente {row['sale']} FCFA"
                f" · commission {row['recorded']} FCFA · nouveau barème {row['new_amount']} FCFA"
                f" · {'facturable' if row['billable'] else 'non facturable'}"
            )
        billable = sum(row["recorded"] for row in lines if row["house"] and row["billable"])
        self.stdout.write(f"Dont commissions facturables sur boutiques maison : {billable} FCFA")
