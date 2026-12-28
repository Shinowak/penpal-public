#!/usr/bin/env bash
# Start PenPal from the source folder (Linux/macOS). Windows/macOS users get a packaged app instead.
cd "$(dirname "$(readlink -f "$0")")"
exec .venv/bin/python -m penpal "$@"
