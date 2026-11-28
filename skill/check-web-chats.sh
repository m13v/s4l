#!/usr/bin/env bash
# Public chat runs in the hosted text-only handler. launchd waits for the
# request to finish so cleanup cannot be killed with a background subshell.
set -euo pipefail
cd "$(dirname "$0")/../scripts"
exec /opt/homebrew/bin/python3.11 -c 'from http_api import api_post; api_post("/api/v1/web-chat/process", {})'
