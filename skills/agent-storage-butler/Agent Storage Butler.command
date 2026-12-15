#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec python3 -B scripts/agent_storage_butler.py gui --open
