# ── Stage 1 : builder ──────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Dépendances système pour psycopg2 + Pillow + argon2-cffi
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    libjpeg-dev \
    libwebp-dev \
    zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

# Installer les dépendances Python
COPY requirements.txt .
RUN pip install --upgrade pip && \
    pip install --prefix=/install -r requirements.txt


# ── Stage 2 : runtime ──────────────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings.prod \
    PORT=8000

# Libs runtime seulement (pas build-essential)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    libjpeg62-turbo \
    libwebp7 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copier les packages Python depuis le builder
COPY --from=builder /install /usr/local

# Copier le code source
COPY . .

# Créer les dossiers nécessaires et un user non-root
# -m : cree /home/hayaflash. Sans HOME existant, Gunicorn journalise
# « Control server error: [Errno 13] Permission denied: '/home/hayaflash' » (F-118).
RUN groupadd -r hayaflash && useradd -r -m -d /home/hayaflash -g hayaflash hayaflash && \
    mkdir -p /app/staticfiles /app/media /app/logs && \
    chown -R hayaflash:hayaflash /app

USER hayaflash

# Collecter les fichiers statiques à la construction
RUN python manage.py collectstatic --noinput --clear 2>/dev/null || true

EXPOSE 8000

# Healthcheck (F-56). En production SECURE_SSL_REDIRECT repond 301 a toute requete
# sans X-Forwarded-Proto: https : sans cet en-tete, `curl -f` prenait ce 301 pour
# un succes et la vue (base + cache) ne s'executait jamais. On emule le proxy de
# l'hote. Pas de `curl -L` : la redirection vise https://localhost:8000 alors que
# Gunicorn ne parle qu'en HTTP (echec SSL). Garde-fou : core/tests_healthcheck.py.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD curl -f -H 'X-Forwarded-Proto: https' http://localhost:8000/health/ || exit 1

# Gunicorn avec workers géo-précalculés (2*CPU + 1)
CMD ["sh", "-c", "gunicorn config.wsgi:application \
  --bind 0.0.0.0:${PORT} \
  --workers ${GUNICORN_WORKERS:-3} \
  --threads ${GUNICORN_THREADS:-2} \
  --worker-class sync \
  --timeout 120 \
  --keep-alive 5 \
  --log-level info \
  --logger-class config.gunicorn_logging.MaskedLogger \
  --access-logfile - \
  --error-logfile -"]


# ── Stage 3 : studio (HayaStudio, SPEC_09) ─────────────────────────────────────
# Image du seul worker `worker-studio` : rembg + onnxruntime CPU, modele telecharge
# au BUILD (U2NET_HOME) pour ne rien telecharger au demarrage. L'image `runtime` (web)
# n'est pas modifiee. Build : docker build --target studio -t hayaflash-studio .
FROM runtime AS studio
USER root
ENV U2NET_HOME=/models
# Modele telecharge au build : u2netp | silueta | isnet-general-use. Pour en changer a
# l'execution, il doit avoir ete telecharge au build (--build-arg STUDIO_REMBG_MODEL=...).
ARG STUDIO_REMBG_MODEL=silueta
ENV STUDIO_REMBG_MODEL=${STUDIO_REMBG_MODEL}
# F-229 : requirements-studio.txt inclut requirements.txt (-r), a copier a cote de lui.
COPY requirements.txt /tmp/requirements.txt
COPY requirements-studio.txt /tmp/requirements-studio.txt
RUN pip install --no-cache-dir -r /tmp/requirements-studio.txt && \
    mkdir -p /models && \
    python -c "import os; from rembg import new_session; new_session(os.environ['STUDIO_REMBG_MODEL'])" && \
    chown -R hayaflash:hayaflash /models
USER hayaflash


# ── Stage 4 : site (etage par defaut, F-203) ───────────────────────────────────
# Doit rester le DERNIER : un `docker build` sans `--target` construit le dernier etage.
# Le script de deploiement deja present sur le serveur est celui qui construit la
# version suivante : sans cet etage, il produirait l'image studio pour le site.
FROM runtime AS site
