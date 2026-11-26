# syntax=docker/dockerfile:1

# ---------- Estágio 1: compila as rotinas COBOL com GnuCOBOL ----------
FROM python:3.12-slim-bookworm AS cobol-build
RUN apt-get update \
    && apt-get install -y --no-install-recommends gnucobol3 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY cobol/ ./cobol/
RUN mkdir -p cobol/bin \
    && for src in cobol/src/*.cob; do \
         name="$(basename "$src" .cob)"; \
         echo ">> cobc $name"; \
         cobc -x -free -Wall -I cobol/copybooks -o "cobol/bin/$name" "$src"; \
       done

# ---------- Estágio 2: runtime enxuto (Python + libcob) ----------
FROM python:3.12-slim-bookworm AS runtime
RUN apt-get update \
    && apt-get install -y --no-install-recommends libcob4 \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    LB_BASE_DIR=/srv/legacybridge \
    LB_CUSTOMER_FILE=/var/lib/legacybridge/customers.dat \
    LB_LOG_DIR=/var/log/legacybridge

RUN useradd --system --uid 10001 --home-dir /srv/legacybridge legacy \
    && mkdir -p /srv/legacybridge /var/lib/legacybridge /var/log/legacybridge \
    && chown -R legacy:legacy /var/lib/legacybridge /var/log/legacybridge

WORKDIR /srv/legacybridge
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY cobol/copybooks ./cobol/copybooks
COPY cobol/data ./cobol/data
COPY --from=cobol-build /build/cobol/bin ./cobol/bin
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

USER legacy
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=2)"

ENTRYPOINT ["entrypoint.sh"]
# Um worker: métricas e buffer de operações são por processo; a concorrência vem do threadpool.
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--proxy-headers"]
