#!/usr/bin/env bash
set -euo pipefail
# Never enable shell tracing: input and generated configuration contain credentials.
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
OPENCODE_VERSION="${OPENCODE_VERSION:-2.2.7}"

command -v python3 >/dev/null 2>&1 || { echo 'python3 is required' >&2; exit 1; }

# A previous --no-modify-path install is usable without touching the login profile.
if ! command -v opencode >/dev/null 2>&1 && [ -x "${HOME}/.opencode/bin/opencode" ]; then
  export PATH="${HOME}/.opencode/bin:${PATH}"
fi

if ! command -v opencode >/dev/null 2>&1; then
  echo "opencode not found: installing ${OPENCODE_VERSION} via https://opencode.ai/v2/install" >&2
  if ! curl -fsSL https://opencode.ai/v2/install | bash -s -- --version "${OPENCODE_VERSION}" --no-modify-path; then
    echo "opencode installation failed; retry manually: curl -fsSL https://opencode.ai/v2/install | bash -s -- --version ${OPENCODE_VERSION} --no-modify-path" >&2
    exit 1
  fi
  export PATH="${HOME}/.opencode/bin:${PATH}"
  if [ ! -e /usr/local/bin/opencode ] && [ -w /usr/local/bin ] && [ -x "${HOME}/.opencode/bin/opencode" ]; then
    ln -s "${HOME}/.opencode/bin/opencode" /usr/local/bin/opencode \
      || echo 'warning: could not link /usr/local/bin/opencode; ~/.opencode/bin is on PATH for this run' >&2
  fi
fi

if ! command -v opencode >/dev/null 2>&1; then
  echo 'opencode is installed but not on PATH: add ~/.opencode/bin to PATH and rerun' >&2
  exit 1
fi

opencode_version="$(opencode --version 2>/dev/null)" \
  || { echo 'opencode --version failed; reinstall via https://opencode.ai/v2/install' >&2; exit 1; }
if [[ "${opencode_version}" =~ ([0-9]+)\.([0-9]+) ]]; then
  if (( BASH_REMATCH[1] < 2 || (BASH_REMATCH[1] == 2 && BASH_REMATCH[2] < 2) )); then
    echo "opencode ${opencode_version} is too old: >=2.2 required; set OPENCODE_VERSION and reinstall" >&2
    exit 1
  fi
else
  echo "Cannot parse opencode version '${opencode_version}': >=2.2 required" >&2
  exit 1
fi

exec python3 "$ROOT/scripts/install.py" "$@"
