#!/usr/bin/env bash
# Uso: ./scripts/deploy.sh <resource-group> <prefix> [location]
set -euo pipefail
RG=${1:?resource group}; PREFIX=${2:?prefix}; LOC=${3:-eastus2}

az group create -n "$RG" -l "$LOC" >/dev/null
OUT=$(az deployment group create -g "$RG" -f infra/main.bicep -p prefix="$PREFIX" --query properties.outputs -o json)
j() { echo "$OUT" | python3 -c "import sys,json;print(json.load(sys.stdin)['$1']['value'])"; }

ACR=$(j acrName); API_URL=$(j apiUrl); ENVN=$(j envName); IDENT=$(j identityId); CID=$(j identityClientId)
TAG=$(date +%Y%m%d%H%M%S)

# Build en ACR (targets multi-stage)
az acr build -r "$ACR" -t cia-api:$TAG    --target api    .
az acr build -r "$ACR" -t cia-ingest:$TAG --target ingest .

az containerapp update -g "$RG" -n "${PREFIX}-api" --image "$ACR.azurecr.io/cia-api:$TAG" >/dev/null

# Job de ingesta (manual): re-ejecutar tras subir documentos al Blob
az containerapp job create -g "$RG" -n "${PREFIX}-ingest" --environment "$ENVN" \
  --trigger-type Manual --replica-timeout 3600 \
  --image "$ACR.azurecr.io/cia-ingest:$TAG" \
  --registry-server "$ACR.azurecr.io" --registry-identity "$IDENT" \
  --mi-user-assigned "$IDENT" --cpu 1 --memory 2Gi \
  --secrets redis-pwd="$(az redis list-keys -g "$RG" -n "$(j redisHost | cut -d. -f1)" --query primaryKey -o tsv)" \
  --env-vars AZURE_CLIENT_ID="$CID" \
    AZURE_OPENAI_ENDPOINT="$(j openaiEndpoint)" \
    AZURE_SEARCH_ENDPOINT="$(j searchEndpoint)" AZURE_SEARCH_INDEX=cia-knowledge \
    DOCINTEL_ENDPOINT="$(j docintelEndpoint)" \
    STORAGE_ACCOUNT_URL="https://$(j storageAccount).blob.core.windows.net" \
    REDIS_HOST="$(j redisHost)" REDIS_PASSWORD=secretref:redis-pwd >/dev/null || echo "Job ya existe; actualice con 'az containerapp job update'."

echo "API: $API_URL"
echo "Siguiente: subir documentos -> az storage blob upload-batch --auth-mode login --account-name $(j storageAccount) -d cia-raw -s data/raw"
echo "Crear índice (una vez, local con az login): python -m src.ingest.create_index"
echo "Ingestar: az containerapp job start -g $RG -n ${PREFIX}-ingest"
