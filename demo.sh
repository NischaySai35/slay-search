#!/usr/bin/env bash
# Before and after for each blocker, on local fixture pages. No network, no keys.
#   bash demo.sh          all scenes, one after another
#   bash demo.sh --step   wait for Enter between scenes (for recording)
#   bash demo.sh 3        only the scene for blocker 3
cd "$(dirname "$0")" && exec python3 tests/demo.py "$@"
