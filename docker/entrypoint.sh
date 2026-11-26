#!/bin/sh
set -e
# Primeira execução: semeia o arquivo de dados no volume.
if [ ! -f "$LB_CUSTOMER_FILE" ]; then
  echo "entrypoint: semeando $LB_CUSTOMER_FILE"
  cp /srv/legacybridge/cobol/data/customers.dat "$LB_CUSTOMER_FILE"
fi
exec "$@"
