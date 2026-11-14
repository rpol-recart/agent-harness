#!/usr/bin/env bash
set -euo pipefail
# Never enable shell tracing: input and generated configuration contain credentials.
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if ! command -v opencode >/dev/null 2>&1; then
  printf '%s\n' 'Install opencode >=2.2 first: curl -fsSL https://opencode.ai/install | bash' >&2
  exit 1
fi
command -v python3 >/dev/null 2>&1 || { echo 'python3 is required' >&2; exit 1; }
exec python3 "$ROOT/scripts/install.py" "$@"
