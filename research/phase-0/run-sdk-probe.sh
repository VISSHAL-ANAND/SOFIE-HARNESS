#!/usr/bin/env bash
# Run only in a disposable Linux development environment. No live model credentials.
set -euo pipefail
pin=d98c6c183c72d0f9aa66108721b2a27c04936df2
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
for cmd in git bun python3 unshare ip timeout; do
  command -v "$cmd" >/dev/null || { echo "BLOCKED: missing $cmd" >&2; exit 2; }
done
[[ $(bun --version) == 1.4.4 ]] || { echo "BLOCKED: upstream requires Bun 1.4.4" >&2; exit 2; }
# Fail closed if a private network namespace cannot be created.
unshare --user --map-root-user --net -- bash -c 'ip link set lo up' || { echo "BLOCKED: loopback-only network namespace unavailable" >&2; exit 2; }
work=$(mktemp -d)
probe=''
cleanup() { if [[ -n "$probe" ]]; then rm -f -- "$probe"; fi; rm -rf -- "$work"; }
trap cleanup EXIT
mkdir -p "$work/home"
checkout=${1:-"$work/opencode"}
if [[ ! -e "$checkout" ]]; then
  env -i PATH="$PATH" HOME="$work/home" GIT_TERMINAL_PROMPT=0 git clone --depth 1 --branch v2.5.1 --single-branch https://github.com/anomalyco/opencode.git "$checkout"
fi
checkout=$(cd -- "$checkout" && pwd)
[[ $(git -C "$checkout" rev-parse HEAD) == "$pin" ]] || { echo "BLOCKED: wrong upstream commit" >&2; exit 2; }
[[ -z $(git -C "$checkout" status --porcelain) ]] || { echo "BLOCKED: checkout is not clean" >&2; exit 2; }
echo "Upstream: $pin; Bun: $(bun --version); Python: $(python3 --version)"
# Dependency setup may use the network; no user credentials or external inference.
(cd "$checkout" && env -i PATH="$PATH" HOME="$work/home" CI=1 bun install --frozen-lockfile)
probe=$(mktemp --suffix=.ts "$checkout/packages/sdk/test/sofie-probe-XXXXXX")
cp -- "$root/research/phase-0/sdk_probe.ts" "$probe"
# Only loopback is available inside the namespace. The host environment is cleared.
env -i PATH="$PATH" HOME="$work/home" XDG_CONFIG_HOME="$work/home/.config" XDG_DATA_HOME="$work/home/.local/share" XDG_CACHE_HOME="$work/home/.cache" XDG_STATE_HOME="$work/home/.local/state" CI=1 \
  unshare --user --map-root-user --net -- bash -euo pipefail -c '
    ip link set lo up
    python3 "$1" --self-test
    python3 "$1" --port 8765 &
    mock=$!
    trap '\''kill "$mock" 2>/dev/null || true; wait "$mock" 2>/dev/null || true'\'' EXIT
    python3 - <<'\''PY'\''
import json, time, urllib.request
for i in range(50):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8765/v1/models", timeout=1) as response:
            assert json.load(response)["data"][0]["id"] == "sofie-mock"
        break
    except OSError:
        time.sleep(0.1)
else:
    raise SystemExit("Mock readiness timeout")
PY
    cd "$2/packages/sdk"
    timeout --kill-after=10s 180s bun run "$3"
  ' bash "$root/research/phase-0/mock_provider.py" "$checkout" "$probe"
