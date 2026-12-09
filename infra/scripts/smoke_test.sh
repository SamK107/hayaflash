#!/bin/bash
# Smoke test post-deploy HayaFlash
# Usage: [SMOKE_HOST=<domaine>] bash infra/scripts/smoke_test.sh [BASE_URL]
#
# BASE_URL : par defaut le Nginx du conteneur en loopback, sur HAYAFLASH_HTTP_PORT
#   (8020 pour la pile staging, 8021 pour la pile prod, cf. docker-compose.production.yml).
# SMOKE_HOST : optionnel, valeur de l'en-tete Host (le domaine public) quand on
#   teste par 127.0.0.1 : sinon Django refuse le Host (ALLOWED_HOSTS).
#
# SMOKE_PUBLIC_URL : optionnel, URL publique (ex. https://staging.hayaflash.com). Sans lui,
#   la sonde /media/ passe par BASE_URL et ne voit PAS une regle /media/ du Nginx de l'hote.
# SMOKE_MEDIA_PAGE : page publique d'ou tirer la premiere image (defaut /ventes/).
# SMOKE_REQUIRE_MEDIA=1 : echec (et non avertissement) si la page n'affiche aucune image.
#
# Une URL n'est OK que si le serveur repond en 2xx : une redirection, une
# erreur client ou serveur, ou une connexion impossible est un ECHEC (F-35).
set -e

BASE="${1:-http://127.0.0.1:${HAYAFLASH_HTTP_PORT:-8020}}"
PASS=0
FAIL=0

# Un fichier PAR execution : avec un nom fixe, deux smoke tests simultanes
# (staging et prod sur le meme hote, ou les tests en parallele) lisaient la
# reponse l'un de l'autre.
BODY=$(mktemp)
trap 'rm -f "$BODY"' EXIT

# Le Nginx de l'hote (qui termine TLS en production) pose X-Forwarded-Proto ;
# sans lui, Django (SECURE_SSL_REDIRECT) repondrait 301 vers https.
CURL_ARGS=(-H "X-Forwarded-Proto: https")
if [ -n "${SMOKE_HOST:-}" ]; then
  CURL_ARGS+=(-H "Host: ${SMOKE_HOST}")
fi

check() {
  local desc="$1" url="$2" pattern="$3"
  local http_code
  # Pas de -f : avec -f, curl imprime le code puis sort en erreur, et le
  # `|| echo 000` d'avant l'ajoutait au code (« 500000 », « 000000 »), jamais
  # egal a « 000 ». Ici le code vient de -w seul ; `|| true` ne change rien a
  # la sortie (curl n'imprime « 000 » que si aucune reponse n'est recue).
  http_code=$(curl -s -o "$BODY" -w "%{http_code}" --max-time 15 \
    "${CURL_ARGS[@]}" "$url" 2>/dev/null) || true
  if [ -z "$http_code" ] || [ "$http_code" = "000" ]; then
    echo "FAIL [$desc] — connexion impossible à $url"
    FAIL=$((FAIL+1))
    return
  fi
  if ! [[ "$http_code" =~ ^2[0-9][0-9]$ ]]; then
    echo "FAIL [$desc] — HTTP $http_code (2xx attendu) sur $url"
    FAIL=$((FAIL+1))
    return
  fi
  if [ -n "$pattern" ] && ! grep -q "$pattern" "$BODY" 2>/dev/null; then
    echo "FAIL [$desc] — HTTP $http_code mais pattern '$pattern' absent"
    FAIL=$((FAIL+1))
    return
  fi
  echo "OK   [$desc] — HTTP $http_code"
  PASS=$((PASS+1))
}

# Sonde /media/ (F-169). Le 06/12/2026, toutes les images de staging repondaient 404 par le
# domaine public alors que la pile (port 8020) les servait en 200 : une regle `location /media/`
# du vhost HestiaCP de l'hote interceptait la requete. Aucune autre sonde ne lit un fichier du
# volume des medias. On prend la premiere image d'une page publique et on la demande par le
# chemin que prend un visiteur : 200 ET un type image/* sont exiges.
check_media() {
  local page="${SMOKE_MEDIA_PAGE:-/ventes/}" tmp code out ctype path url
  tmp=$(mktemp)
  code=$(curl -s -o "$tmp" -w "%{http_code}" --max-time 15 \
    "${CURL_ARGS[@]}" "$BASE$page" 2>/dev/null) || true
  if ! [[ "$code" =~ ^2[0-9][0-9]$ ]]; then
    echo "FAIL [Image /media/] — page source $BASE$page inaccessible (HTTP ${code:-000})"
    FAIL=$((FAIL+1))
    rm -f "$tmp"
    return
  fi
  # Images uniquement, hors notes vocales (404 voulu : prod.conf).
  path=$(grep -oiE '/media/[^"'"'"' )?<>]+\.(jpe?g|png|webp|gif)' "$tmp" \
    | grep -v '^/media/delivery/audio/' | head -n 1) || true
  rm -f "$tmp"
  if [ -z "$path" ]; then
    if [ "${SMOKE_REQUIRE_MEDIA:-0}" = "1" ]; then
      echo "FAIL [Image /media/] — aucune image /media/ sur $page (SMOKE_REQUIRE_MEDIA=1)"
      FAIL=$((FAIL+1))
    else
      echo "WARN [Image /media/] — aucune image /media/ sur $page : sonde non exercee"
    fi
    return
  fi
  if [ -n "${SMOKE_PUBLIC_URL:-}" ]; then
    # Chemin du visiteur : pas d'en-tetes forces, on traverse le Nginx de l'hote.
    url="${SMOKE_PUBLIC_URL%/}$path"
    out=$(curl -s -o /dev/null -w "%{http_code} %{content_type}" --max-time 15 "$url" 2>/dev/null) || true
  else
    url="$BASE$path"
    out=$(curl -s -o /dev/null -w "%{http_code} %{content_type}" --max-time 15 \
      "${CURL_ARGS[@]}" "$url" 2>/dev/null) || true
    echo "NOTE [Image /media/] — SMOKE_PUBLIC_URL non defini : le Nginx de l'hote n'est pas couvert"
  fi
  code="${out%% *}"
  ctype="${out#* }"
  if [ "$code" != "200" ]; then
    echo "FAIL [Image /media/] — HTTP ${code:-000} (200 attendu) sur $url"
    FAIL=$((FAIL+1))
  elif ! [[ "$ctype" =~ ^image/ ]]; then
    echo "FAIL [Image /media/] — HTTP 200 mais type '$ctype' (image/* attendu) sur $url"
    FAIL=$((FAIL+1))
  else
    echo "OK   [Image /media/] — HTTP 200 $ctype"
    PASS=$((PASS+1))
  fi
}

echo "=== HayaFlash Smoke Test : $BASE ==="

# /health/ : DB + cache (503 « degraded » si l'un tombe) — GOVERNANCE_SECURITE.md cat. 2 (F-52)
check "Health (DB + cache)" "$BASE/health/"        '"status":"ok"'
check "Page d'accueil"      "$BASE/"               "HayaFlash"
check "Page login"          "$BASE/login/"          "Se connecter"
check "Page ventes publiq." "$BASE/ventes/"         ""
check "API flash-sales"     "$BASE/api/v1/flash-sales/" ""
check "Manifest PWA"        "$BASE/static/manifest.json" "HayaFlash"
check_media

echo ""
echo "=== Résultat : $PASS OK / $FAIL FAIL ==="

if [ "$FAIL" -gt 0 ]; then
  echo "SMOKE TEST FAILED"
  exit 1
fi

echo "SMOKE TEST PASSED"
