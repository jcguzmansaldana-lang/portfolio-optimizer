#!/usr/bin/env bash
# Uso: ./scripts/deploy.sh <GCP_PROJECT_ID> [region]
set -euo pipefail

PROJECT="${1:?Falta el ID del proyecto de Google Cloud}"
REGION="${2:-southamerica-west1}"
SERVICE="portfolio-optimizer"

gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com --project "$PROJECT"

# max-instances acota el gasto: la URL es pública y sin autenticación.
gcloud run deploy "$SERVICE" --source . \
  --project "$PROJECT" --region "$REGION" \
  --allow-unauthenticated \
  --cpu 1 --memory 1Gi --concurrency 4 \
  --min-instances 0 --max-instances 3 --timeout 60

URL="$(gcloud run services describe "$SERVICE" \
  --project "$PROJECT" --region "$REGION" --format 'value(status.url)')"
echo "URL: $URL"
curl --fail --silent --show-error -X POST "$URL/optimize-portfolio" \
  -F "file=@data/returns.csv" -F "risk_level=1.0" -F "max_weight=0.15"
echo
