from __future__ import annotations

import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from accounts.models import SellerProfile, SignupOrigin
from accounts.services.payment_number import set_payment_phone
from distrib.services.phones import display_phone
from accounts.services.signup import record_signup, schedule_team_alert, signup_summary
from accounts.services.users import get_user_by_phone
from core.legal import (
    LEGAL_ACCEPTANCE_REQUIRED_MESSAGE,
    LEGAL_CGU_VERSION,
    LEGAL_LAST_UPDATED,
    LEGAL_PRIVACY_VERSION,
    record_legal_acceptances,
)
from core.services import honeypot, rate_limit
from distrib.services.phones import CALLING_CODE_CHOICES, DEFAULT_CALLING_CODE, build_e164
from core.services.rate_limit import (
    LOGIN_RATE_LIMIT_MESSAGE,
    REGISTER_PHONE_RATE_LIMIT_MESSAGE,
    REGISTER_RATE_LIMIT_MESSAGE,
)
from core.services.client_ip import get_client_ip
from flash_sales.market_entry import get_market_entry
from orders.services.client_confirmation import confirmation_enabled
from partners.services import attribution as partner_attribution

logger = logging.getLogger(__name__)

# Affiche seulement quand le mot de passe saisi est correct (accounts/backends.py).
INACTIVE_ACCOUNT_MESSAGE = (
    "Votre compte n'est pas encore actif. Contactez le support HayaFlash "
    "sur WhatsApp depuis votre numéro inscrit."
)
# F-16 : message unique pour « numero deja pris » et « numero invalide » ; le
# gabarit en fait un lien vers /login/ (accounts/register.html).
REGISTER_NEUTRAL_MESSAGE = (
    "Impossible de créer ce compte avec ces informations. "
    "Si vous avez déjà un compte, connectez-vous."
)
REGISTER_FAILED_MESSAGE = (
    "Impossible de créer le compte pour le moment. Réessayez dans quelques instants."
)

# Limites de debit (valeurs : settings.RATELIMIT_*, core/services/rate_limit.py, fail-open).
# Le verrou par telephone + IP (5 echecs / 30 min) est gere par django-axes
# (config/settings/base.py, AXES_*) : pas de verrou "telephone seul" ici, sinon
# n'importe qui bloquerait un vendeur en pleine vente.

# Inscription : limite par IP (settings.RATELIMIT_REGISTER_IP) + honeypot signe
# (core/services/honeypot.py : champ piege + horodatage signe, erreur generique).

# ── helpers ────────────────────────────────────────────────────────────────


def _normalize(raw: str) -> str:
    """Normalize phone: strip spaces, ensure leading +."""
    phone = raw.strip().replace(" ", "").replace("-", "")
    if phone and not phone.startswith("+"):
        # assume Mali (+223) if no country code and starts with 0 or 7/6/9
        if phone.startswith("0"):
            phone = "+223" + phone[1:]
        else:
            phone = "+223" + phone
    return phone


def _phone_is_valid(phone: str) -> bool:
    from accounts.models import phone_validator

    try:
        phone_validator(phone)
    except ValidationError:
        return False
    return True


def _phone_errors(
    phone: str, password: str, password2: str, business_name: str
) -> list[str]:
    from django.contrib.auth import get_user_model

    from accounts.services.passwords import password_policy_errors

    errs = []
    if not phone:
        errs.append("Le numéro de téléphone est obligatoire.")
    if not business_name.strip():
        errs.append("Le nom de votre boutique est obligatoire.")
    # F-17 : validateurs Django (8 caracteres minimum, mot de passe courant,
    # tout numerique, similarite avec le numero / le nom de la boutique).
    errs.extend(
        password_policy_errors(
            password,
            get_user_model()(phone=phone, display_name=business_name),
        )
    )
    if password != password2:
        errs.append("Les deux mots de passe ne correspondent pas.")
    return errs


# ── views ──────────────────────────────────────────────────────────────────


def home(request):
    # La page marketing est accessible à tous (vendeur connecté ou simple visiteur).
    # Le template adapte la navbar selon l'état d'authentification.
    return render(
        request,
        "core/home.html",
        {
            "partner_banner": partner_attribution.landing_banner(request),
            "market_entry": get_market_entry(),
        },
    )


def _post_login_redirect_target(user) -> str:
    """
    Route par defaut apres connexion : la plupart des comptes sont des
    vendeurs (SellerProfile), mais un compte staff cree via createsuperuser
    (ou tout futur compte non-vendeur) n'en a pas. Sans ce garde-fou,
    seller_home_view plante en 500 (RelatedObjectDoesNotExist) des la
    redirection post-connexion — decouvert en auditant la connexion d'un
    compte staff (voir Phase 10.0).
    """
    has_shop = SellerProfile.objects.filter(user=user).exists()
    if not has_shop and user.is_staff:
        return "platform_admin"
    # Grossiste actif : son espace /distrib/ (Accueil + onglets), meme connecte
    # depuis /login/ ou l'icone PWA vendeur, sans devoir saisir l'URL.
    if getattr(settings, "DISTRIB_ENABLED", False):
        from distrib.access import get_distributor_or_none

        if get_distributor_or_none(user) is not None:
            return "distrib:home"
    return "seller_home"


def _safe_next_url(request) -> str | None:
    """`?next=` valide ou None (F-06 : pas de redirection ouverte).

    Seul l'hote de la requete (deja controle contre ALLOWED_HOSTS par Django)
    est accepte ; en HTTPS, une cible http:// est refusee. Les URLs externes,
    `//hote`, `javascript:` et les variantes avec antislash sont ignorees : on
    retombe alors sur la page par defaut.
    """
    candidate = request.GET.get("next", "")
    # Antislash refuse d'emblee (les navigateurs le lisent comme « / ») ; seuls
    # un chemin absolu « /... » ou une URL http(s) complete sont consideres.
    if "\\" in candidate or not candidate.startswith(("/", "http://", "https://")):
        return None
    if url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return None


def login_view(request):
    if request.user.is_authenticated:
        return redirect(_post_login_redirect_target(request.user))

    error = None

    if request.method == "POST":
        raw_phone = request.POST.get("phone", "").strip()
        password = request.POST.get("password", "")

        if rate_limit.login_ip_limited(request):
            return render(
                request,
                "accounts/login.html",
                {"error": LOGIN_RATE_LIMIT_MESSAGE},
                status=429,
            )

        if not raw_phone or not password:
            error = "Veuillez renseigner votre téléphone et votre mot de passe."
        else:
            phone = _normalize(raw_phone)
            user = authenticate(request, username=phone, password=password)
            if user is not None:
                login(request, user)
                return redirect(_safe_next_url(request) or _post_login_redirect_target(user))
            elif getattr(request, "hf_inactive_login", False):
                error = INACTIVE_ACCOUNT_MESSAGE
            else:
                error = "Numéro de téléphone ou mot de passe incorrect."

    # Lien « Espace grossiste » : inutile si l'on vient deja de /distrib/.
    distrib_login_link = getattr(settings, "DISTRIB_ENABLED", False) and not request.GET.get(
        "next", ""
    ).startswith("/distrib/")
    return render(
        request, "accounts/login.html", {"error": error, "distrib_login_link": distrib_login_link}
    )


def _payment_phone_context() -> dict:
    """Case facultative « autre numéro Orange Money » à l'inscription (SPEC_06 F3.3)."""
    return {"payment_phone_ui": confirmation_enabled(), "calling_codes": CALLING_CODE_CHOICES}


def register_view(request):
    if request.user.is_authenticated:
        return redirect("seller_home")

    errors = []
    payment_phone_ui = confirmation_enabled()  # SPEC_06 F3.3
    new_payment_phone = ""
    # Pre-remplissage du « Code partenaire » depuis le cookie de recommandation.
    cookie_code = partner_attribution.clean_code(
        request.COOKIES.get(partner_attribution.COOKIE_NAME, "")
    )
    form_data = {"partner_code": cookie_code}

    if request.method == "POST":
        raw_phone = request.POST.get("phone", "").strip()
        password = request.POST.get("password", "")
        password2 = request.POST.get("password2", "")
        business_name = request.POST.get("business_name", "").strip()
        accept_terms = bool(request.POST.get("accept_terms"))
        # Programme partenaires (F-133) : code saisi valide > cookie hf_ref valide > rien.
        typed_code = request.POST.get("partner_code", "").strip()
        cookie_referral_code = request.COOKIES.get(partner_attribution.COOKIE_NAME, "")

        form_data = {
            "partner_code": typed_code,
            "phone": raw_phone,
            "business_name": business_name,
            "accept_terms": accept_terms,
            "other_payment_phone": payment_phone_ui and bool(request.POST.get("other_payment_phone")),
            "payment_calling_code": request.POST.get("payment_calling_code", DEFAULT_CALLING_CODE),
            "payment_national": request.POST.get("payment_national", "").strip()[:20],
        }

        ip = get_client_ip(request)
        if rate_limit.register_ip_limited(request):
            return render(
                request,
                "accounts/register.html",
                {**_payment_phone_context(), "errors": [REGISTER_RATE_LIMIT_MESSAGE], "form_data": form_data},
                status=429,
            )

        reason = honeypot.rejection_reason(request.POST)
        if reason:
            logger.info("Inscription bloquee par le honeypot (%s, ip=%s).", reason, ip)
            return render(
                request,
                "accounts/register.html",
                {**_payment_phone_context(), "errors": [honeypot.GENERIC_ERROR], "form_data": form_data},
            )

        phone = _normalize(raw_phone)
        # F-15 : limite par numero (apres l'IP et le honeypot : un robot qui remplit
        # le piege ne consomme pas le quota d'un numero). Message identique que le
        # numero existe ou non.
        if phone and rate_limit.register_phone_limited(phone):
            return render(
                request,
                "accounts/register.html",
                {**_payment_phone_context(), "errors": [REGISTER_PHONE_RATE_LIMIT_MESSAGE], "form_data": form_data},
                status=429,
            )
        errors = _phone_errors(phone, password, password2, business_name)
        if not accept_terms:
            errors.append(LEGAL_ACCEPTANCE_REQUIRED_MESSAGE)
        if form_data["other_payment_phone"]:
            new_payment_phone, payment_error = build_e164(
                form_data["payment_calling_code"], form_data["payment_national"]
            )
            if new_payment_phone is None:
                errors.append(f"Numéro de paiement : {payment_error}")

        if not errors:
            # F-16 : numero deja pris ET numero invalide donnent le MEME message,
            # neutre. Chaque branche paie un hachage du mot de passe (Argon2 en
            # production) comme une creation reelle, pour qu'une difference de
            # duree ne revele pas l'existence d'un compte.
            if not _phone_is_valid(phone) or get_user_by_phone(phone):
                make_password(password)
                errors.append(REGISTER_NEUTRAL_MESSAGE)

        if not errors:
            from django.contrib.auth import get_user_model

            User = get_user_model()
            try:
                with transaction.atomic():
                    user = User.objects.create_user(
                        phone=phone,
                        password=password,
                        display_name=business_name,
                    )
                    SellerProfile.objects.create(
                        user=user,
                        business_name=business_name,
                        signup_origin=SignupOrigin.DIRECT,
                    )
                    record_legal_acceptances(user, request)
                    if new_payment_phone:
                        set_payment_phone(user.seller_profile, new_payment_phone, actor=user, request=request)
                    # Meme transaction que le compte ; ne leve jamais, ne change
                    # rien a la reponse (code valide ou non).
                    referral = partner_attribution.attribute_registration(
                        seller=user.seller_profile,
                        typed_code=typed_code,
                        cookie_code=cookie_referral_code,
                        signup_phone=phone,
                        ip_hash=partner_attribution.request_ip_hash(request),
                    )
                    # Origine et audit, meme transaction ; ne leve jamais.
                    record_signup(user.seller_profile, referral=referral, request=request)
                    schedule_team_alert(user.seller_profile, request=request)
                login(request, user, backend="accounts.backends.PhoneAuthBackend")
                messages.success(
                    request, f"Bienvenue ! Votre boutique '{business_name}' est prete."
                )
                response = redirect("seller_home")
                if partner_attribution.COOKIE_NAME in request.COOKIES:
                    response.delete_cookie(partner_attribution.COOKIE_NAME)
                return response
            except IntegrityError:
                # Course sur le numero unique (deux inscriptions simultanees) :
                # meme reponse que « numero deja pris » (F-16).
                errors.append(REGISTER_NEUTRAL_MESSAGE)
            except Exception as exc:
                # F-18 : jamais le texte brut de l'exception a l'utilisateur. Le
                # journal garde le type et une empreinte du numero (jamais le
                # numero ni le mot de passe ; le message d'exception peut les
                # contenir, il n'est donc pas journalise).
                logger.error(
                    "Inscription echouee (%s) %s",
                    type(exc).__name__,
                    rate_limit.phone_key("register", phone),
                )
                errors.append(REGISTER_FAILED_MESSAGE)

    return render(
        request,
        "accounts/register.html",
        {
            **_payment_phone_context(),
            "errors": errors,
            "form_data": form_data,
            "show_login_link": REGISTER_NEUTRAL_MESSAGE in errors,
        },
    )


def logout_view(request):
    if request.method == "POST":
        logout(request)
    return redirect("login")


@login_required
def seller_home_view(request):
    from django.utils import timezone

    from flash_sales.models import FlashSale, FlashSaleStatus
    from flash_sales.services.ordering import live_now_q, upcoming_q
    from orders.models import Order, OrderStatus

    # Garde-fou : un compte sans SellerProfile (staff createsuperuser, lien
    # /seller/ favori/partage par erreur) plantait ici en 500. Staff ->
    # /platform-admin/. Autres comptes : page explicative -- l'ancienne
    # redirection vers /login/ bouclait (login renvoie un compte connecte vers
    # /seller/). Cible des redirections de accounts.access.seller_required.
    seller = getattr(request.user, "seller_profile", None)
    if seller is None:
        if request.user.is_staff:
            return redirect("platform_admin")
        return render(request, "seller/no_profile.html")

    # Par l'heure (comme les pages publiques) : une vente dont l'heure de fin
    # est passee n'est plus "a venir / en cours", meme si Celery ne l'a pas
    # encore fermee.
    now = timezone.now()
    active_qs = FlashSale.objects.filter(
        live_now_q(now) | upcoming_q(now), owner=seller
    )
    recent_qs = (
        FlashSale.objects.filter(owner=seller)
        .exclude(live_now_q(now) | upcoming_q(now))
        .exclude(status=FlashSaleStatus.CANCELLED)
    )
    # F-75 : les cartes affichent le vrai total (COUNT), pas la taille de la
    # liste tranchee ci-dessous ([:5] / [:3]).
    active_total = active_qs.count()
    recent_total = recent_qs.count()
    active_sales = active_qs.order_by("start_time")[:5]
    recent_sales = recent_qs.order_by("-start_time")[:3]

    total_orders = Order.objects.filter(flash_sale__owner=seller).count()
    # Ligne d'etat de l'en-tete. « En cours » = par l'heure (point 15) ;
    # « a traiter » = statut pending uniquement (meme definition que la pastille
    # « Commandes » de la navigation, core/context_processors.py).
    live_count = FlashSale.objects.filter(live_now_q(now), owner=seller).count()
    to_process_count = Order.service_objects.filter(
        flash_sale__owner=seller, status=OrderStatus.PENDING
    ).count()

    return render(
        request,
        "seller/home.html",
        {
            "active_sales": active_sales,
            "recent_sales": recent_sales,
            "active_total": active_total,
            "recent_total": recent_total,
            "total_orders": total_orders,
            "live_count": live_count,
            "to_process_count": to_process_count,
            # SPEC_06 F3.3 : invite a saisir le numero ou les clientes te paient.
            "payment_phone_banner": confirmation_enabled()
            and not seller.is_house_shop
            and not seller.payment_phone,
            # F-191 : une fois saisi, le numero reste visible avec « Modifier ».
            "payment_phone_current": display_phone(seller.payment_phone)
            if confirmation_enabled() and not seller.is_house_shop and seller.payment_phone
            else "",
            "seller_initials": _initials(request.user.display_name),
            "seller_first_name": (request.user.display_name or "").split(" ")[0],
        },
    )


def _initials(display_name: str) -> str:
    """Deux lettres pour la pastille de l'en-tete (« Awa Traore » -> « AT »)."""
    words = (display_name or "").split()
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    if words:
        return words[0][:2].upper()
    return "HF"


@staff_member_required
def platform_admin_dashboard(request):
    """Tableau de bord de pilotage HayaFlash (staff only, compte unique proprietaire)."""
    from datetime import timedelta

    from django.db.models import Count, Sum
    from django.utils import timezone

    from core.services import shop_stats
    from flash_sales.models import FlashSale
    from flash_sales.services.ordering import live_now_q
    from orders.models import Order
    from subscriptions.models import Subscription, SubscriptionPayment
    from subscriptions.services.platform_reporting import (
        get_orange_remittance_summary,
        get_revenue_breakdown,
        get_subscribed_sellers,
        get_subscription_revenue_timeline_monthly,
        get_subscription_revenue_ytd,
        revenue_payments,
    )

    now = timezone.now()
    month_start = now - timedelta(days=30)

    context = {
        # SPEC_06 F2.2 : boutiques maison distinguees. L'alerte d'inscription est celle de
        # `integration/alertes` (`signups` ci-dessous) : une seule implementation.
        "shop_breakdown": shop_stats.shop_breakdown(),
        "house_live_sales": FlashSale.objects.filter(live_now_q(), owner__is_house_shop=True).count(),
        "house_orders_month": Order.service_objects.filter(
            created_at__gte=month_start, flash_sale__owner__is_house_shop=True
        ).count(),
        "signups": signup_summary(now=now),
        "total_sellers": SellerProfile.objects.filter(is_active=True).count(),
        "subs_by_plan": (
            Subscription.objects.values("plan")
            .annotate(count=Count("id"))
            .order_by("plan")
        ),
        "live_sales": FlashSale.objects.filter(live_now_q()).count(),
        "total_orders_month": Order.service_objects.filter(
            created_at__gte=month_start
        ).count(),
        # CA = paiements reussis hors tests de paiement (tarif special "test").
        "mrr": (
            revenue_payments()
            .filter(paid_at__gte=month_start)
            .aggregate(total=Sum("amount"))["total"]
            or 0
        ),
        "total_revenue": (
            revenue_payments().aggregate(total=Sum("amount"))["total"] or 0
        ),
        "revenue_breakdown_30d": get_revenue_breakdown(since=month_start),
        "revenue_breakdown_all": get_revenue_breakdown(),
        "revenue_ytd": get_subscription_revenue_ytd(),
        # Serialise dans le template via |json_script (CSP : pas de JS inline).
        "revenue_timeline": get_subscription_revenue_timeline_monthly(),
        "orange": get_orange_remittance_summary(),
        "subscribed_sellers": get_subscribed_sellers(),
        "distrib_enabled": getattr(settings, "DISTRIB_ENABLED", False),
        "recent_payments": (
            SubscriptionPayment.objects.select_related("seller__user").order_by(
                "-created_at"
            )[:20]
        ),
    }
    return render(request, "core/platform_admin.html", context)


@staff_member_required
def platform_admin_shops(request):
    """Liste des boutiques par ordre d'inscription (staff only, lecture seule)."""
    from analytics.services import monthly_report

    search = (request.GET.get("q") or "").strip()[:80]
    newest_first = request.GET.get("ordre") == "recent"
    origin = request.GET.get("origine", "")
    if origin not in SignupOrigin.values:
        origin = ""
    return render(
        request,
        "core/platform_admin_shops.html",
        {
            "shops": monthly_report.list_shops(
                search=search, newest_first=newest_first, origin=origin
            ),
            "origin": origin,
            "origin_choices": SignupOrigin.choices,
            "q": search,
            "newest_first": newest_first,
        },
    )


@staff_member_required
def platform_admin_shop_report(request, pk: int):
    """Fiche de résultats mensuelle d'une boutique (staff only, lecture seule)."""
    from django.shortcuts import get_object_or_404
    from django.utils import timezone

    from analytics.services import monthly_report as mr

    seller = get_object_or_404(
        SellerProfile.objects.select_related("user", "subscription"), pk=pk
    )
    reg = timezone.localtime(seller.created_at)
    first = (reg.year, reg.month)
    cur = mr.current_month()
    # Mois demandé ; sinon (ou hors bornes) dernier mois complet, ramené au
    # mois d'inscription pour une boutique créée ce mois-ci.
    chosen = mr.parse_month(request.GET.get("mois"))
    if chosen is None or not (first <= chosen <= cur):
        chosen = max(mr.default_month(), first)
    year, month = chosen
    bilan = mr.shop_bilan(seller, year, month)
    prev_m = mr.previous_month(year, month)
    next_m = mr.next_month(year, month)
    return render(
        request,
        "core/platform_admin_shop_report.html",
        {
            "seller": seller,
            "shop_name": seller.business_name or seller.user.display_name,
            "plan": mr.effective_plan(seller),
            "wa_url": "" if seller.is_house_shop else mr.wa_link(seller.user.phone),
            "report": bilan["report"],
            "bilan": bilan,
            "selected": f"{year}-{month:02d}",
            "choices": mr.month_choices(seller.created_at),
            "prev_value": f"{prev_m[0]}-{prev_m[1]:02d}" if prev_m >= first else "",
            "next_value": f"{next_m[0]}-{next_m[1]:02d}" if next_m <= cur else "",
            "last_sale": mr.shop_last_sale(seller),
        },
    )


def _legal_context() -> dict:
    return {
        "cgu_version": LEGAL_CGU_VERSION,
        "privacy_version": LEGAL_PRIVACY_VERSION,
        "legal_last_updated": LEGAL_LAST_UPDATED,
        # Identite de l'editeur et de l'hebergeur : lue dans les reglages, jamais en dur.
        "legal_entity_name": settings.LEGAL_ENTITY_NAME,
        "legal_entity_address": settings.LEGAL_ENTITY_ADDRESS,
        "legal_entity_rccm": settings.LEGAL_ENTITY_RCCM,
        "legal_host_name": settings.LEGAL_HOST_NAME,
        "legal_host_address": settings.LEGAL_HOST_ADDRESS,
        "legal_host_phone": settings.LEGAL_HOST_PHONE,
    }


def legal_privacy(request):
    return render(request, "core/legal/privacy.html", _legal_context())


def legal_terms(request):
    from subscriptions.services.plans import get_duration_days

    context = _legal_context()
    context["plan_durations"] = {
        plan: get_duration_days(plan) for plan in ("medium", "pro")
    }
    return render(request, "core/legal/terms.html", context)


def legal_notice(request):
    return render(request, "core/legal/notice.html", _legal_context())


def guide_premiere_vente(request):
    """Guide public illustré « Ta première vente flash, étape par étape » (carrousel)."""
    from core.guide import SLIDES

    return render(request, "core/guide_premiere_vente.html", {"slides": SLIDES})


def service_worker(request):
    """
    Sert le service worker a la RACINE (/sw.js).

    Un SW servi depuis /static/sw.js n'a pour portee que /static/ : il ne
    controle aucune page, donc ni le mode hors ligne ni les criteres
    d'installabilite PWA de Chrome (bandeau "Installer" jamais propose).
    """
    from pathlib import Path

    from django.conf import settings
    from django.contrib.staticfiles import finders
    from django.http import Http404, HttpResponse

    path = finders.find("sw.js")
    # Repli : collectstatic (prod) puis source du depot (settings de test,
    # STATICFILES_DIRS vide et pas de collectstatic).
    for base in (settings.STATIC_ROOT, Path(settings.BASE_DIR) / "static"):
        if path or not base:
            break
        candidate = Path(base) / "sw.js"
        path = str(candidate) if candidate.exists() else None
    if not path:
        raise Http404("sw.js introuvable")
    with open(path, "rb") as fh:
        body = fh.read()
    response = HttpResponse(body, content_type="application/javascript; charset=utf-8")
    response["Service-Worker-Allowed"] = "/"
    # Le navigateur doit toujours revalider le SW pour recevoir les mises a jour.
    response["Cache-Control"] = "no-cache"
    return response


def robots_txt(request):
    """robots.txt. Staging (SITE_NOINDEX) : tout interdit, aucun sitemap annonce (D8)."""
    template = "robots_noindex.txt" if settings.SITE_NOINDEX else "robots.txt"
    body = render(request, template).content
    return HttpResponse(body, content_type="text/plain; charset=utf-8")
