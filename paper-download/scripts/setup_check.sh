#!/usr/bin/env bash
# setup_check.sh — verify the (minimal) dependencies for paper-download.
# Core pipeline needs ONLY: python3 (stdlib) + curl.  No pip packages.
# pdftotext (poppler) is OPTIONAL, used only to verify a PDF's title.
set -u
ok=1
say(){ printf "%-12s %s\n" "$1" "$2"; }

# --- python3 ---
if command -v python3 >/dev/null 2>&1; then
  say "python3" "OK ($(python3 --version 2>&1))"
else
  ok=0; say "python3" "MISSING"
  echo "    install: macOS -> 'brew install python3' | Debian/Ubuntu -> 'sudo apt install -y python3' | Fedora -> 'sudo dnf install -y python3'"
fi

# --- curl ---
if command -v curl >/dev/null 2>&1; then
  say "curl" "OK ($(curl --version 2>&1 | head -1 | awk '{print $1,$2}'))"
else
  ok=0; say "curl" "MISSING"
  echo "    install: macOS -> preinstalled / 'brew install curl' | Debian/Ubuntu -> 'sudo apt install -y curl' | Fedora -> 'sudo dnf install -y curl'"
fi

# --- pdftotext (optional) ---
if command -v pdftotext >/dev/null 2>&1; then
  say "pdftotext" "OK (optional)"
else
  say "pdftotext" "not installed (OPTIONAL — only for title verification)"
  echo "    install: macOS -> 'brew install poppler' | Debian/Ubuntu -> 'sudo apt install -y poppler-utils' | Fedora -> 'sudo dnf install -y poppler-utils'"
fi

# --- stdlib sanity (no pip needed) ---
if command -v python3 >/dev/null 2>&1; then
  python3 - <<'PY' 2>/dev/null && say "py-stdlib" "OK (json, urllib, concurrent.futures, ssl)" || { ok=0; say "py-stdlib" "BROKEN python install"; }
import json, re, urllib.request, concurrent.futures, ssl, subprocess  # noqa
PY
fi

echo
if [ "$ok" = 1 ]; then echo "READY ✅  — run: python3 download_papers.py INPUT --out DIR --email you@example.com"
else echo "NOT READY ❌ — install the MISSING items above, then re-run this check."; fi
