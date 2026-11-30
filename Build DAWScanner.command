#!/bin/bash
# Bouwt DAWScanner.app en de .dmg in dist/. Dubbelklik in Finder om te starten.
cd "$(dirname "$0")" || exit 1
mkdir -p .logs
PY=packaging/.venv/bin/python3
[ -x "$PY" ] || PY=$(command -v python3.12 || command -v python3)
echo "DAWScanner bouwen met $PY — dit duurt een paar minuten."
"$PY" mkapp.py --target macos 2>&1 | tee .logs/build.log
status=${PIPESTATUS[0]}
echo
if [ "$status" -eq 0 ]; then
  echo "KLAAR. De nieuwe .dmg staat in dist/."
  open dist
else
  echo "MISLUKT (code $status). Zie .logs/build.log."
fi
echo "BUILD-EINDE $status" >> .logs/build.log
read -n 1 -s -r -p "Druk op een toets om dit venster te sluiten."
