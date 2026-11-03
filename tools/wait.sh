#!/usr/bin/env bash
# Wait until the API answers (it only starts after the database and migrations), then say so.
API=${1:-http://localhost:8000}

for _ in $(seq 1 90); do
  if curl -sf "$API/ready" >/dev/null; then
    echo "Ready.  Docs: $API/docs"
    exit 0
  fi
  sleep 2
done

echo "The API did not answer within 3 minutes. Look at: make logs" >&2
exit 1
