#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec python3 -B scripts/agent_media.py gui --open
