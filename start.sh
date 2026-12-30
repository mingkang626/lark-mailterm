#!/bin/sh
set -eu
cd "$(dirname "$0")"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$PWD/.uv-cache}"
exec uv run --locked --no-dev python -m hub "$@"
