#!/usr/bin/env bash
# Packages sma_tqqq and updates the sma-tqqq Lambda behind CloudFront.
#
#   scripts/deploy-aws.sh              # update code only
#   scripts/deploy-aws.sh --configure  # also set handler/timeout/memory
#
# Needs an AWS CLI profile with lambda:UpdateFunctionCode (and
# lambda:UpdateFunctionConfiguration for --configure). Defaults match the
# original deployment; override with env vars.
set -euo pipefail
cd "$(dirname "$0")/.."

PROFILE="${SMA_TQQQ_AWS_PROFILE:-perso}"
REGION="${SMA_TQQQ_AWS_REGION:-us-east-1}"
FUNCTION="${SMA_TQQQ_FUNCTION:-sma-tqqq}"
ZIP="$(mktemp -t sma-tqqq-lambda-XXXX).zip"

trap 'rm -f "$ZIP"' EXIT
zip -qr "$ZIP" sma_tqqq -x 'sma_tqqq/__pycache__/*'

if [ "${1:-}" = "--configure" ]; then
  aws lambda update-function-configuration \
    --profile "$PROFILE" --region "$REGION" --function-name "$FUNCTION" \
    --handler sma_tqqq.aws.handler --timeout 40 --memory-size 256 \
    --no-cli-pager >/dev/null
  aws lambda wait function-updated \
    --profile "$PROFILE" --region "$REGION" --function-name "$FUNCTION"
fi

aws lambda update-function-code \
  --profile "$PROFILE" --region "$REGION" --function-name "$FUNCTION" \
  --zip-file "fileb://$ZIP" --no-cli-pager >/dev/null
aws lambda wait function-updated \
  --profile "$PROFILE" --region "$REGION" --function-name "$FUNCTION"

echo "deployed $FUNCTION in $REGION"
echo "check:   curl -s https://d10rsbyet4uff1.cloudfront.net/healthz"
echo "page:    https://d10rsbyet4uff1.cloudfront.net (CloudFront caches ~5 min)"
