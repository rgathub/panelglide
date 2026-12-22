#!/bin/sh
# Writes the exact versions and hashes of all packages. Run it after changing a .in file, or with --upgrade for newer versions.
set -eu
cd "$(dirname "$0")"
export UV_CUSTOM_COMPILE_COMMAND="sh requirements/lock.sh"
lock() { name=$1; shift; uv pip compile --quiet --generate-hashes "$name.in" -o "$name.txt" "$@"; }
lock image-intel --python-version 3.13 --python-platform x86_64-unknown-linux-gnu "$@"
lock image-nvidia --python-version 3.13 --python-platform x86_64-unknown-linux-gnu "$@"
lock dev --universal --python-version 3.11 "$@"
lock audit --universal --python-version 3.13 "$@"
lock fuzz --python-version 3.11 --python-platform x86_64-unknown-linux-gnu "$@"
