#!/usr/bin/env bash
# Opens a URL in your default browser. Used by `make docs`.
# Usage: bash scripts/open.sh http://localhost:8000/docs
set -u

url="${1:-}"
if [ -z "$url" ]; then
  echo "usage: bash scripts/open.sh URL"
  exit 1
fi

case "$(uname -s)" in
  Darwin)
    open "$url"
    ;;
  MINGW* | MSYS* | CYGWIN*)
    cmd.exe /c start "" "$url"
    ;;
  Linux)
    if grep -qi microsoft /proc/version 2>/dev/null; then
      cmd.exe /c start "" "$url"                      # Windows Subsystem for Linux
    elif command -v xdg-open > /dev/null; then
      xdg-open "$url" > /dev/null 2>&1
    else
      echo "No browser opener found. Open this in your browser: $url"
    fi
    ;;
  *)
    echo "Open this in your browser: $url"
    ;;
esac
