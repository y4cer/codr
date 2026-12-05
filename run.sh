#!/bin/sh
set -eu
launcher=$(readlink -f -- "$0")
cd -- "$(dirname -- "$launcher")"
exec /usr/bin/python3 -m codr "$@"
