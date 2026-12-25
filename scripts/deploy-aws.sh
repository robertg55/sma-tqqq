#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

PROFILE=${AWS_PROFILE:-perso}
REGION=${AWS_REGION:-us-east-1}
FN=${SMA_TQQQ_FUNCTION:-sma-tqqq}
ZIP=$(mktemp -u /tmp/sma-tqqq-XXXXXX.zip)

python3 - "$ZIP" <<'EOF'
import os, sys, zipfile
with zipfile.ZipFile(sys.argv[1], "w", zipfile.ZIP_DEFLATED) as z:
    for root, dirs, files in os.walk("sma_tqqq"):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for f in sorted(files):
            if f.endswith(".py"):
                p = os.path.join(root, f)
                z.write(p, p)
EOF

aws lambda update-function-code --profile "$PROFILE" --region "$REGION" \
  --function-name "$FN" --zip-file "fileb://$ZIP" --publish >/dev/null
rm -f "$ZIP"
aws lambda wait function-updated --profile "$PROFILE" --region "$REGION" --function-name "$FN"
echo "deployed $FN in $REGION"
