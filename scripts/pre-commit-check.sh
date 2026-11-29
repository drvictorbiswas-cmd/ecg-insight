#!/usr/bin/env bash
set -euo pipefail

echo "Checking staged files for secrets and risky patterns..."

STAGED_FILES=$(git diff --cached --name-only --diff-filter=ACM)

if [ -z "$STAGED_FILES" ]; then
  echo "No staged files to check."
  exit 0
fi

# 1. Block .env or key files from being staged
if echo "$STAGED_FILES" | grep -E '(^|/)\.env(\..+)?$|\.(pem|key|p12|pfx)$'; then
  echo "ERROR: Sensitive environment or key file staged for commit!"
  exit 1
fi

# 2. Check staged diffs for common token/key assignments or eval usage
STAGED_DIFF=$(git diff --cached -U0)

if echo "$STAGED_DIFF" | grep -E '^\+.*\b(AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z\-_]{35}|-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----)\b'; then
  echo "ERROR: Potential secret/key detected in staged diff!"
  exit 1
fi

if echo "$STAGED_DIFF" | grep -E '^\+.*\beval\s*\('; then
  echo "ERROR: Avoid eval() in new/modified code."
  exit 1
fi

echo "Pre-commit security check passed."
