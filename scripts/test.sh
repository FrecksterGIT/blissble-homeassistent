#!/bin/sh
# Run the tests inside the Home Assistant container image (ships bleak and
# bleak-retry-connector). Usage: ./scripts/test.sh [pytest args]
set -eu
cd "$(dirname "$0")/.."
IMAGE="${HA_IMAGE:-ghcr.io/home-assistant/home-assistant:stable}"
exec docker run --rm --entrypoint "" \
  -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$PWD:/work:ro" -w /work \
  "$IMAGE" \
  sh -c 'pip install -q pytest >/dev/null 2>&1 && python -m pytest -q -p no:cacheprovider -W ignore::DeprecationWarning tests "$@"' sh "$@"
