"""API DRF pour la page "Publication rapide" (gestion en masse des produits
d'une vente flash, catalogue reutilisable entre ventes).

Toutes les routes sont montees sous
`/api/v1/flash-sales/<flash_sale_pk>/products/...` (voir config/api_urls.py)
et n'exposent que les donnees du vendeur authentifie (ownership verifiee via
SellerOwnershipMixin) -- DEFAULT_PERMISSION_CLASSES=IsAuthenticated et le
throttling global (config/settings/base.py) s'appliquent deja.
"""

from __future__ import annotations


from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Prefetch, Q
from django.db.models.deletion import ProtectedError
from django.http import HttpResponse
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from core.models import audit
from core.validators import MAX_IMAGE_BYTES
from distrib.services.pricing import product_price_alert

from .mixins import SellerOwnershipMixin
from .models import FlashSaleProduct, Product, ProductMedia
from .services.images import (
    add_product_image,
    max_photos_for_seller,
    replace_primary_image,
    set_image_role,
)
from .services.photo_matching import propose
from .serializers import (
    FlashSaleProductBulkUpdateSerializer,
    FlashSaleProductSerializer,
    ProductCatalogSerializer,
)
from .services import sale_lock
from .services.naming import compose_product
from .services.crud import (
    adjust_stock,
    attach_product_to_sale,
    create_product,
)

MAX_BULK_IMAGES = 30


class FlashSaleProductViewSet(SellerOwnershipMixin, viewsets.ViewSet):
    """Pas de ModelViewSet classique : les operations sont des actions
    metier (catalog / bulk-update / duplicate-from / preview-images / add-image)
    plutot que du CRUD REST generique sur FlashSaleProduct."""

    def _sale(self, flash_sale_pk):
        return self.get_owned_flash_sale(flash_sale_pk)

    def _writable_sale(self, flash_sale_pk):
        """Vente du vendeur, refusee (409) si elle est en lecture seule (F-192)."""
        sale = self._sale(flash_sale_pk)
        if sale_lock.edit_mode(sale) == sale_lock.LOCKED:
            raise _SaleLocked(sale_lock.MSG_LOCKED)
        return sale

    @action(detail=False, methods=["get"], url_path="catalog")
    def catalog(self, request, flash_sale_pk=None):
        """GET .../catalog/ -- catalogue complet du vendeur + etat actuel
        de cette vente, pour pre-remplir la grille Publication rapide."""
        seller = self.get_seller_profile()
        sale = self._sale(flash_sale_pk)

        # La grille n'affiche que `media[0]` : la photo principale en tete.
        media_prefetch = Prefetch(
            "media", queryset=ProductMedia.objects.order_by("-is_primary", "order", "id")
        )
        links_qs = (
            FlashSaleProduct.objects.filter(flash_sale=sale)
            .select_related("product")
            .prefetch_related(
                Prefetch(
                    "product__media",
                    queryset=ProductMedia.objects.order_by("-is_primary", "order", "id"),
                )
            )
            .order_by("display_order", "-created_at")
        )
        linked_product_ids = list(links_qs.values_list("product_id", flat=True))

        catalog_qs = Product.objects.filter(owner=seller).prefetch_related(media_prefetch)
        include_archived = request.query_params.get("include_archived") in ("1", "true", "True")
        if not include_archived:
            # Un produit masque (is_active=False -- "n'existe plus"/"pas
            # encore pret a lancer") n'encombre plus la grille par defaut :
            # c'etait la source de confusion (produits perimes noyant la
            # liste). On garde neanmoins visibles ceux deja lies a CETTE
            # vente, meme masques entretemps, pour ne pas faire disparaitre
            # une ligne deja selectionnee sans explication.
            catalog_qs = catalog_qs.filter(
                Q(is_active=True) | Q(pk__in=linked_product_ids)
            )
        catalog_qs = catalog_qs.order_by("-created_at")

        return Response(
            {
                "catalog": ProductCatalogSerializer(
                    catalog_qs, many=True, context={"request": request}
                ).data,
                "flash_sale_products": FlashSaleProductSerializer(
                    links_qs, many=True, context={"request": request}
                ).data,
                "existing_product_ids": list(
                    links_qs.values_list("product_id", flat=True)
                ),
                "max_photos": max_photos_for_seller(seller.pk),
            }
        )

    @action(detail=False, methods=["post"], url_path="bulk-update")
    def bulk_update(self, request, flash_sale_pk=None):
        """POST .../bulk-update/ -- cree/met a jour en une fois les lignes
        de la grille (produits existants du catalogue et/ou nouveaux
        produits), avec prix promo, stock et ordre propres a cette vente.
        Transaction atomique : soit tout passe, soit rien n'est ecrit.
        """
        seller = self.get_seller_profile()
        sale = self._writable_sale(flash_sale_pk)
        is_live = sale_lock.edit_mode(sale) == sale_lock.LIVE

        payload = FlashSaleProductBulkUpdateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        mutations = payload.validated_data["mutations"]

        created_count = 0
        updated_count = 0
        errors: list[dict] = []
        touched_link_ids: list[int] = []
        results: list[dict] = []  # {index, product_id} par mutation reussie,
        # dans l'ordre d'envoi -- permet au front de retrouver l'id du
        # produit nouvellement cree pour lui attacher une photo en attente
        # (envoi groupe -> nouvelle ligne, cf. FlashSaleProductViewSet.preview_images).

        try:
            with transaction.atomic():
                # Meme ordre de verrouillage que create_order (ids croissants) : evite
                # l'interblocage avec une commande multi-produits. Le traitement et la
                # reponse suivent toujours l'ordre d'envoi des mutations.
                _lock_existing_products_ascending(seller, mutations)
                for index, mutation in enumerate(mutations):
                    try:
                        product_new = mutation.get("product_new")
                        if "paid_price" in mutation and (mutation["paid_price"] or 0) <= 0:
                            errors.append(
                                {
                                    "index": index,
                                    "product_id": mutation.get("product_id"),
                                    "code": "price",
                                    "error": "Mets le prix.",
                                }
                            )
                            continue
                        if product_new:
                            fields = {
                                "name": product_new["name"],
                                "description": product_new.get("description", ""),
                            }
                            if "choices" in product_new:  # lot E
                                try:
                                    fields = compose_product(
                                        seller=seller,
                                        category=sale.effective_category,
                                        choices=product_new["choices"],
                                        **fields,
                                    )
                                except DjangoValidationError as exc:
                                    errors.append(
                                        {
                                            "index": index,
                                            "product_id": None,
                                            "code": "choices",
                                            "error": " ".join(exc.messages),
                                        }
                                    )
                                    continue
                            product = create_product(
                                owner=seller,
                                **fields,
                                price=product_new["price"],
                                stock=product_new["stock"],
                                unit=product_new.get("unit", "piece"),
                            )
                            created_count += 1
                        else:
                            product = Product.objects.get(
                                pk=mutation["product_id"], owner=seller
                            )
                            refusal = _live_refusal(sale, product, mutation) if is_live else None
                            if refusal:
                                errors.append(_locked_error(index, product.pk, refusal))
                                continue
                            alert = _price_alert_for_mutation(sale, product, mutation)
                            if alert and mutation.get("price_confirm") != alert["level"]:
                                errors.append(
                                    {
                                        "index": index,
                                        "product_id": product.pk,
                                        "code": "price_confirm",
                                        "level": alert["level"],
                                        "error": alert["message"],
                                    }
                                )
                                continue
                            new_stock = mutation.get("stock")
                            # Produit importe d'un grossiste (Distrib) : son stock vient
                            # uniquement de l'allocation (allocate / take_back). La grille
                            # ne peut pas le modifier, sinon "stock affiche" > "alloue".
                            if hasattr(product, "distrib_import"):
                                new_stock = None
                            # F-183 : `product` est relu sous verrou. Un stock saisi sur une
                            # valeur perimee effacerait les ventes passees entre-temps.
                            seen = mutation.get("stock_seen")
                            if (
                                new_stock is not None
                                and seen is not None
                                and seen != product.stock_available
                            ):
                                errors.append(
                                    {
                                        "index": index,
                                        "product_id": product.pk,
                                        "code": "stock_changed",
                                        "error": (
                                            f"« {product.name} » : le stock a changé pendant ta "
                                            f"saisie (il en reste {product.stock_available}). "
                                            "Recharge la page puis recommence."
                                        ),
                                    }
                                )
                                continue
                            if (
                                new_stock is not None
                                and new_stock < product.stock_available
                                and sale_lock.in_live_sale(product)
                            ):
                                errors.append(_locked_error(index, product.pk, sale_lock.MSG_STOCK))
                                continue
                            if new_stock is not None:
                                adjust_stock(
                                    product=product, new_stock_available=new_stock
                                )
                            updated_count += 1

                        fsp = attach_product_to_sale(
                            flash_sale=sale,
                            product=product,
                            promo_price=mutation.get("promo_price"),
                            display_order=mutation.get("display_order", 0),
                            is_active=mutation.get("is_active", True),
                        )
                        touched_link_ids.append(fsp.pk)
                        results.append({"index": index, "product_id": product.pk})

                        audit(
                            "flashsaleproduct.bulk_update",
                            entity_type="FlashSaleProduct",
                            entity_id=fsp.pk,
                            actor=request.user,
                            request=request,
                            operation="create" if product_new else "update",
                            price_confirmed=mutation.get("price_confirm", ""),
                            product_id=product.pk,
                            flash_sale_id=sale.pk,
                            is_admin_action=request.user.is_staff,
                            acting_for_seller_id=seller.pk,
                        )
                    except Product.DoesNotExist:
                        errors.append(
                            {
                                "index": index,
                                "product_id": mutation.get("product_id"),
                                "error": "Produit introuvable pour ce vendeur.",
                            }
                        )
                    except Exception as exc:  # validation metier (create_product, etc.)
                        errors.append(
                            {
                                "index": index,
                                "product_id": mutation.get("product_id"),
                                "error": str(exc),
                            }
                        )

                if errors:
                    # Aucune mutation partielle : une ligne en erreur annule
                    # tout le lot (comportement explicite, pas de succes
                    # partiel silencieux sur une operation groupee).
                    raise _BulkValidationFailed(errors)
        except _BulkValidationFailed:
            return Response(
                {
                    "detail": "Certaines lignes sont invalides, aucune modification enregistrée.",
                    "errors": errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        links = FlashSaleProduct.objects.filter(pk__in=touched_link_ids).select_related(
            "product"
        )
        return Response(
            {
                "created_count": created_count,
                "updated_count": updated_count,
                "results": results,
                "flash_sale_products": FlashSaleProductSerializer(
                    links, many=True, context={"request": request}
                ).data,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["post"], url_path="duplicate-from")
    def duplicate_from(self, request, flash_sale_pk=None):
        """POST .../duplicate-from/ {"previous_sale_id": N} -- reprend la
        liste de produits (+ prix promo) d'une vente precedente du meme
        vendeur comme point de depart pour la vente courante."""
        seller = self.get_seller_profile()
        sale = self._writable_sale(flash_sale_pk)

        previous_sale_id = request.data.get("previous_sale_id")
        if not previous_sale_id:
            return Response(
                {"detail": "previous_sale_id est requis."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        previous_sale = self.get_owned_flash_sale(previous_sale_id)
        if previous_sale.pk == sale.pk:
            return Response(
                {"detail": "Impossible de dupliquer une vente sur elle-même."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        created = []
        with transaction.atomic():
            previous_links = FlashSaleProduct.objects.filter(
                flash_sale=previous_sale, is_active=True
            ).select_related("product")
            for link in previous_links:
                fsp, was_created = FlashSaleProduct.objects.get_or_create(
                    flash_sale=sale,
                    product=link.product,
                    defaults={
                        "promo_price": link.promo_price,
                        "display_order": link.display_order,
                        "is_active": True,
                    },
                )
                if was_created:
                    created.append(fsp.pk)

            audit(
                "flashsale.duplicate_products",
                entity_type="FlashSale",
                entity_id=sale.pk,
                actor=request.user,
                request=request,
                from_sale_id=previous_sale.pk,
                count=len(created),
                is_admin_action=request.user.is_staff,
                acting_for_seller_id=seller.pk,
            )

        links = FlashSaleProduct.objects.filter(flash_sale=sale).select_related("product")
        return Response(
            {
                "duplicated_count": len(created),
                "flash_sale_products": FlashSaleProductSerializer(
                    links, many=True, context={"request": request}
                ).data,
            }
        )

    def _checked_photo(self, request, flash_sale_pk):
        """(produit du vendeur, fichier) d'un envoi de photo, ou une Response d'erreur."""
        seller = self.get_seller_profile()
        self._writable_sale(flash_sale_pk)

        product_id = str(request.data.get("product_id") or "")
        file = request.FILES.get("file")
        if not product_id or not file:
            return Response(
                {"detail": "product_id et file sont requis."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        product = (
            Product.objects.filter(pk=product_id, owner=seller).first()
            if product_id.isdigit()
            else None
        )
        if product is None:
            return Response(
                {"detail": "Produit introuvable pour ce vendeur."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if file.size > MAX_IMAGE_BYTES:
            return Response(
                {"detail": "Fichier > 5 Mo."}, status=status.HTTP_400_BAD_REQUEST
            )
        if not (file.content_type or "").startswith("image/"):
            return Response(
                {"detail": "Type de fichier non-image."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return product, file

    @staticmethod
    def _photo_response(request, product, media):
        fresh = Product.objects.prefetch_related("media").get(pk=product.pk)
        primary = fresh.primary_image
        return Response(
            {
                "media_id": media.pk,
                "product_id": product.pk,
                "url": request.build_absolute_uri(media.file.url),
                "primary_url": request.build_absolute_uri(primary.file.url),
                "photo_count": len(fresh.images),
            },
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=False,
        methods=["post"],
        url_path="assign-image",
        parser_classes=[MultiPartParser, FormParser],
    )
    def assign_image(self, request, flash_sale_pk=None):
        """POST .../assign-image/ (multipart: `file`, `product_id`, `role`
        facultatif) -- REMPLACE la photo principale d'un produit ; le reste de
        la galerie est conserve. Le fichier est valide avant toute suppression."""
        checked = self._checked_photo(request, flash_sale_pk)
        if isinstance(checked, Response):
            return checked
        product, file = checked
        try:
            with transaction.atomic():
                media = replace_primary_image(product=product, image_file=file)
                if request.data.get("role"):
                    set_image_role(media, request.data["role"])
        except DjangoValidationError as exc:
            return Response(
                {"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST
            )
        return self._photo_response(request, product, media)

    @action(
        detail=False,
        methods=["post"],
        url_path="add-image",
        parser_classes=[MultiPartParser, FormParser],
    )
    def add_image(self, request, flash_sale_pk=None):
        """POST .../add-image/ (multipart: `file`, `product_id`, `role`
        facultatif) -- AJOUTE une photo a la galerie, dans la limite du plan."""
        checked = self._checked_photo(request, flash_sale_pk)
        if isinstance(checked, Response):
            return checked
        product, file = checked
        try:
            media = add_product_image(
                product=product,
                image_file=file,
                role=request.data.get("role") or ProductMedia.Role.FREE,
            )
        except DjangoValidationError as exc:
            return Response(
                {"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST
            )
        return self._photo_response(request, product, media)

    @action(detail=False, methods=["post"], url_path="bulk-upload-images")
    def bulk_upload_images_gone(self, request, flash_sale_pk=None):
        """Ancien envoi groupe, retire (il attribuait les photos sans demander).
        Reste declare pour une page ouverte avant la mise a jour : 410 explicite,
        rien n'est ecrit. Reponse en texte : l'ancien script affiche alors son
        message d'erreur au lieu de ne rien dire."""
        return HttpResponse(
            "Cette page n'est plus à jour. Rechargez-la pour envoyer vos photos.",
            status=410,
            content_type="text/plain; charset=utf-8",
        )

    @action(detail=False, methods=["post"], url_path="preview-images")
    def preview_images(self, request, flash_sale_pk=None):
        """POST .../preview-images/ {"filenames": [...], "product_order": [...]}
        -- propose ou ira chaque photo d'un envoi groupe. N'ECRIT RIEN : la
        vendeuse corrige puis confirme, photo par photo (add-image ou
        assign-image). Convention de nommage : products/services/photo_matching."""
        seller = self.get_seller_profile()
        self._writable_sale(flash_sale_pk)

        filenames = request.data.get("filenames")
        if not isinstance(filenames, list) or not filenames:
            return Response(
                {"detail": "Aucune photo reçue."}, status=status.HTTP_400_BAD_REQUEST
            )
        if len(filenames) > MAX_BULK_IMAGES:
            return Response(
                {"detail": f"Maximum {MAX_BULK_IMAGES} fichiers par envoi."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        order = request.data.get("product_order")
        position_ids = [i for i in order if isinstance(i, int)] if isinstance(order, list) else []

        catalog = list(
            Product.objects.filter(owner=seller).prefetch_related("media").order_by("name", "pk")
        )
        products = []
        for product in catalog:
            primary = product.primary_image
            products.append(
                {
                    "id": product.pk,
                    "name": product.name,
                    "photo_count": len(product.images),
                    "primary_url": request.build_absolute_uri(primary.file.url) if primary else None,
                }
            )
        return Response(
            {
                "max_photos": max_photos_for_seller(seller.pk),
                "products": products,
                "assignments": propose([str(f) for f in filenames], catalog, position_ids),
            }
        )

    @action(detail=False, methods=["post"], url_path="archive-product")
    def archive_product(self, request, flash_sale_pk=None):
        """POST .../archive-product/ {"product_id": N, "is_active": bool} --
        masque/reaffiche un produit du catalogue SANS le supprimer (garde
        l'historique de commandes intact). Un produit masque n'apparait
        plus par defaut dans la grille Publication rapide (cf. `catalog`),
        mais reste visible/reactivable via `?include_archived=1`."""
        seller = self.get_seller_profile()
        self._writable_sale(flash_sale_pk)

        product_id = request.data.get("product_id")
        is_active = request.data.get("is_active", False)
        if isinstance(is_active, str):
            is_active = is_active.lower() in ("1", "true")
        try:
            product = Product.objects.get(pk=product_id, owner=seller)
        except (Product.DoesNotExist, TypeError, ValueError):
            return Response(
                {"detail": "Produit introuvable pour ce vendeur."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not is_active and sale_lock.ordered_in_live_sale(product):
            raise _SaleLocked(sale_lock.MSG_KEEP)

        product.is_active = bool(is_active)
        product.save(update_fields=["is_active"])
        audit(
            "product.archive" if not is_active else "product.unarchive",
            entity_type="Product",
            entity_id=product.pk,
            actor=request.user,
            request=request,
            is_admin_action=request.user.is_staff,
            acting_for_seller_id=seller.pk,
        )
        return Response({"product_id": product.pk, "is_active": product.is_active})

    @action(detail=False, methods=["post"], url_path="delete-product")
    def delete_product(self, request, flash_sale_pk=None):
        """POST .../delete-product/ {"product_id": N} -- suppression
        definitive d'un produit du catalogue (ex. doublon, erreur de saisie,
        produit qui n'existe plus du tout). Protegee automatiquement par
        Django (on_delete=PROTECT sur Order/OrderItem.product) des qu'une
        commande existe pour ce produit -- dans ce cas, on renvoie une
        erreur explicite invitant a masquer plutot que supprimer."""
        seller = self.get_seller_profile()
        self._writable_sale(flash_sale_pk)

        product_id = request.data.get("product_id")
        try:
            product = Product.objects.get(pk=product_id, owner=seller)
        except (Product.DoesNotExist, TypeError, ValueError):
            return Response(
                {"detail": "Produit introuvable pour ce vendeur."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if sale_lock.ordered_in_live_sale(product):
            raise _SaleLocked(sale_lock.MSG_KEEP)
        if sale_lock.in_live_sale(product):
            raise _SaleLocked(sale_lock.MSG_NO_DELETE)

        try:
            with transaction.atomic():
                product.delete()
        except ProtectedError:
            return Response(
                {
                    "detail": (
                        "Ce produit a déjà des commandes associées et ne peut "
                        "pas être supprimé définitivement ; masquez-le à la place."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )

        audit(
            "product.delete",
            entity_type="Product",
            entity_id=product_id,
            actor=request.user,
            request=request,
            is_admin_action=request.user.is_staff,
            acting_for_seller_id=seller.pk,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


def _live_refusal(sale, product, mutation) -> str | None:
    """F-192 : sur une vente en cours, un produit deja en vente garde son prix, et
    reste visible s'il a ete commande. Un ajout est libre."""
    link = FlashSaleProduct.objects.filter(flash_sale=sale, product=product).first()
    if link is None:
        return None
    if mutation.get("promo_price") != link.promo_price:
        return sale_lock.MSG_PRICE
    hides = link.is_active and not mutation.get("is_active", True)
    if hides and sale_lock.ordered_in_live_sale(product):
        return sale_lock.MSG_KEEP
    return None


def _locked_error(index: int, product_id, message: str) -> dict:
    return {"index": index, "product_id": product_id, "code": "sale_locked", "error": message}


def _price_alert_for_mutation(sale, product, mutation) -> dict | None:
    """F-195 : alerte sur le prix que la cliente paiera (promo, sinon prix normal).
    Un prix déjà enregistré pour cette vente n'est pas redemandé."""
    promo = mutation.get("promo_price")
    link = FlashSaleProduct.objects.filter(flash_sale=sale, product=product).first()
    if link is not None and link.promo_price == promo:
        return None
    return product_price_alert(product, promo if promo is not None else product.price)


def _lock_existing_products_ascending(seller, mutations) -> None:
    """Verrouille (select_for_update) les produits existants du vendeur vises par le lot,
    par identifiants croissants -- l'ordre de `create_order`, qui verrouille les produits
    de la commande tries par id. A appeler dans la transaction du lot."""
    ids = {
        m["product_id"]
        for m in mutations
        if not m.get("product_new") and m.get("product_id")
    }
    if ids:
        list(
            Product.objects.select_for_update()
            .filter(pk__in=ids, owner=seller)
            .order_by("pk")
            .values_list("pk", flat=True)
        )


class _SaleLocked(APIException):
    status_code = status.HTTP_409_CONFLICT

    def __init__(self, message: str):
        # Chaine simple sous `detail` : c'est ce que lit la page Publication rapide.
        self.detail = {"detail": message}


class _BulkValidationFailed(Exception):
    def __init__(self, errors):
        self.errors = errors
        super().__init__("bulk validation failed")
