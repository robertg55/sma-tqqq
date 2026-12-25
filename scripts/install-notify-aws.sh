#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

PROFILE=${AWS_PROFILE:-perso}
REGION=${AWS_REGION:-us-east-1}
FN=${SMA_TQQQ_FUNCTION:-sma-tqqq}
TOPIC=${SMA_TQQQ_NTFY_TOPIC:-$(grep -s '^SMA_TQQQ_NTFY_TOPIC=' .env | cut -d= -f2-)}
HEARTBEAT=${SMA_TQQQ_NTFY_HEARTBEAT:-0}
ROLE=sma-tqqq-scheduler
SCHEDULE=sma-tqqq-notify

if [ -z "$TOPIC" ]; then
  echo "set SMA_TQQQ_NTFY_TOPIC in .env or the environment first" >&2
  exit 1
fi

aws() { command aws --profile "$PROFILE" --region "$REGION" "$@"; }

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
FN_ARN=$(aws lambda get-function-configuration --function-name "$FN" --query FunctionArn --output text)
BUCKET=$(aws lambda get-function-configuration --function-name "$FN" --query 'Environment.Variables.SMA_TQQQ_S3_BUCKET' --output text)

aws lambda update-function-configuration --function-name "$FN" --environment \
  "{\"Variables\":{\"SMA_TQQQ_S3_BUCKET\":\"$BUCKET\",\"SMA_TQQQ_NTFY_TOPIC\":\"$TOPIC\",\"SMA_TQQQ_NTFY_HEARTBEAT\":\"$HEARTBEAT\"}}" >/dev/null
aws lambda wait function-updated --function-name "$FN"
echo "function env set"

if ! aws iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
  aws iam create-role --role-name "$ROLE" --assume-role-policy-document \
    "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"scheduler.amazonaws.com\"},\"Action\":\"sts:AssumeRole\",\"Condition\":{\"StringEquals\":{\"aws:SourceAccount\":\"$ACCOUNT\"}}}]}" >/dev/null
  aws iam put-role-policy --role-name "$ROLE" --policy-name invoke-"$FN" --policy-document \
    "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":\"lambda:InvokeFunction\",\"Resource\":[\"$FN_ARN\",\"$FN_ARN:*\"]}]}"
  echo "scheduler role created, waiting for it to propagate"
  sleep 12
fi
ROLE_ARN=$(aws iam get-role --role-name "$ROLE" --query Role.Arn --output text)

scripts/deploy-aws.sh

TARGET="{\"Arn\":\"$FN_ARN\",\"RoleArn\":\"$ROLE_ARN\",\"Input\":\"{\\\"action\\\":\\\"notify\\\"}\"}"
if aws scheduler get-schedule --name "$SCHEDULE" >/dev/null 2>&1; then
  ACTION=update-schedule
else
  ACTION=create-schedule
fi
aws scheduler "$ACTION" --name "$SCHEDULE" \
  --schedule-expression 'cron(30 17,20 ? * MON-FRI *)' \
  --schedule-expression-timezone America/New_York \
  --flexible-time-window '{"Mode":"OFF"}' \
  --target "$TARGET" >/dev/null
echo "schedule $SCHEDULE runs weekdays at 17:30 and 20:30 New York time"

OUT=$(mktemp)
aws lambda invoke --function-name "$FN" --payload '{"action":"notify"}' --cli-binary-format raw-in-base64-out "$OUT" >/dev/null
echo "first check: $(cat "$OUT")"
rm -f "$OUT"
