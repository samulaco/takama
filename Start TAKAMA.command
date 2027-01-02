#!/bin/sh
# Start TAKAMA. Double-click, or run from Terminal. The first time it opens the demo;
# after "python3 start.py --setup" it starts your own studio. Ctrl-C in this window closes it.
set -eu
if [ -d "$HOME/.local/bin" ]; then
    export PATH="${PATH:-/usr/bin:/bin}:$HOME/.local/bin"   # Finder starts Terminal with the system PATH only
fi
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)"
exec python3 start.py "$@"
