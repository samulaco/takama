#!/bin/sh
# Double-click to set up a real studio: your name, home folder, private folders, and what is missing.
cd "$(dirname "$0")" || exit 1
exec python3 start.py --setup "$@"
