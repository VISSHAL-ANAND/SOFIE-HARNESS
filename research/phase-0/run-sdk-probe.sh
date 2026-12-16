#!/usr/bin/env bash
# Run only in a disposable Linux development environment. Live mode uses an external credential relay.
set -euo pipefail
pin=d98c6c183c72d0f9aa66108721b2a27c04936df2
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
for cmd in git bun python3 unshare ip timeout curl; do
  command -v "$cmd" >/dev/null || { echo "BLOCKED: missing $cmd" >&2; exit 2; }
done
[[ $(bun --version) == 1.4.4 ]] || { echo "BLOCKED: upstream requires Bun 1.4.4" >&2; exit 2; }
# Explicit opt-in for hosts that prohibit unprivileged user namespaces.
mode=unprivileged
if [[ ${1:-} == --sudo-net ]]; then mode=sudo; shift; fi
live=0
coding=0
if [[ ${1:-} == --coding ]]; then
  [[ $mode == sudo && $# == 6 ]] || { echo "BLOCKED: use coding_pilot.py" >&2; exit 2; }
  coding=1; live=1; relay_socket=$2; live_model=$3; coding_workspace=$5; coding_manifest=$6
  set -- "$4"
  [[ -S "$relay_socket" && -d "$coding_workspace" && -f "$coding_manifest" ]] || exit 2
  [[ $live_model == sofie-code-0 || $live_model == sofie-think-0 ]] || exit 2
elif [[ ${1:-} == --live ]]; then
  [[ $mode == sudo && $# == 4 ]] || { echo "BLOCKED: use live_sdk_relay.py for authorized live tests" >&2; exit 2; }
  live=1; relay_socket=$2; live_model=$3; shift 3
  [[ -S "$relay_socket" ]] || { echo "BLOCKED: missing relay socket" >&2; exit 2; }
  [[ $live_model == sofie-code-0 || $live_model == sofie-think-0 ]] || { echo "BLOCKED: unapproved model" >&2; exit 2; }
fi
[[ $# -le 1 ]] || { echo "Usage: $0 [--sudo-net] [clean-opencode-checkout]" >&2; exit 2; }
(( EUID != 0 )) || { echo "BLOCKED: run this script as your normal user, not root" >&2; exit 2; }
caller_uid=$(id -u)
caller_gid=$(id -g)
if [[ $mode == sudo ]]; then
  for cmd in sudo setpriv; do
    command -v "$cmd" >/dev/null || { echo "BLOCKED: missing $cmd" >&2; exit 2; }
  done
fi
work=$(mktemp -d)
probe=''
cleanup() { if [[ -n "$probe" ]]; then rm -f -- "$probe"; fi; rm -rf -- "$work"; }
trap cleanup EXIT
mkdir -p "$work/home"
# Only the network setup runs with elevated privileges. Drop UID, GID,
# supplementary groups and capabilities before any research code executes.
run_isolated() {
  local -a clean_env=(/usr/bin/env -i PATH="$PATH" HOME="$work/home"
    XDG_CONFIG_HOME="$work/home/.config" XDG_DATA_HOME="$work/home/.local/share"
    XDG_CACHE_HOME="$work/home/.cache" XDG_STATE_HOME="$work/home/.local/state" CI=1)
  if [[ $mode == sudo ]]; then
    sudo -- /usr/bin/unshare --net -- /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin /bin/bash -euc '
      ip link set lo up
      uid=$1; gid=$2; shift 2
      exec /usr/bin/setpriv --reuid "$uid" --regid "$gid" --clear-groups --no-new-privs --bounding-set=-all --inh-caps=-all --ambient-caps=-all -- "$@"
    ' bash "$caller_uid" "$caller_gid" "${clean_env[@]}" "$@"
  else
    "${clean_env[@]}" unshare --user --map-root-user --net -- /bin/bash -euc '
      ip link set lo up
      exec "$@"
    ' bash "$@"
  fi
}
# Check isolation before downloading or executing dependencies.
run_isolated /bin/bash -euo pipefail -c '
  links=$(ip -o link show | cut -d: -f2 | tr -d " ")
  routes=$(ip route show)
  routes6=$(ip -6 route show default)
  [[ $links == lo && -z $routes && -z $routes6 ]]
  if [[ $1 == sudo ]]; then
    [[ $(id -u) == "$2" && $(id -g) == "$3" && $(id -u) != 0 ]]
    grep -Eq "^NoNewPrivs:[[:space:]]+1$" /proc/self/status
    grep -Eq "^CapEff:[[:space:]]+0+$" /proc/self/status
  fi
  echo "Network isolation preflight passed (mode=$1; uid=$(id -u))"
' bash "$mode" "$caller_uid" "$caller_gid" || { echo "BLOCKED: isolated network or privilege-drop preflight failed" >&2; exit 2; }
checkout=${1:-"$work/opencode"}
if [[ ! -e "$checkout" ]]; then
  (( live == 0 )) || { echo "BLOCKED: live tests require existing pinned checkout" >&2; exit 2; }
  env -i PATH="$PATH" HOME="$work/home" GIT_TERMINAL_PROMPT=0 git clone --depth 1 --branch v2.5.1 --single-branch https://github.com/anomalyco/opencode.git "$checkout"
fi
checkout=$(cd -- "$checkout" && pwd)
[[ $(git -C "$checkout" rev-parse HEAD) == "$pin" ]] || { echo "BLOCKED: wrong upstream commit" >&2; exit 2; }
[[ -z $(git -C "$checkout" status --porcelain) ]] || { echo "BLOCKED: checkout is not clean" >&2; exit 2; }
echo "Upstream: $pin; Bun: $(bun --version); Python: $(python3 --version)"
# Dependency setup may use the network; no user credentials or external inference.
# An explicitly supplied disposable checkout survives retries. Reuse only a
# previously successful install for this exact pin and Bun version.
install_marker="$(git -C "$checkout" rev-parse --absolute-git-dir)/sofie-research-install"
install_identity="$pin:bun-$(bun --version)"
if [[ -f "$install_marker" && -d "$checkout/node_modules" && $(cat "$install_marker") == "$install_identity" ]]; then
  echo "Reusing previously installed research dependencies"
else
  (( live == 0 )) || { echo "BLOCKED: live tests require successful locked dependency installation" >&2; exit 2; }
  # Keep only the package cache across attempts, not credentials or user config.
  cache_dir="$(git -C "$checkout" rev-parse --absolute-git-dir)/sofie-bun-cache"
  mkdir -p -- "$cache_dir"
  # Use the same clean environment as installation; fail early on registry outages.
  if ! env -i PATH="$PATH" HOME="$work/home" curl -q --fail --silent --show-error --connect-timeout 10 --max-time 20 --output /dev/null https://registry.npmjs.org/; then
    echo "BLOCKED: npm registry DNS/HTTPS preflight failed; check connection before retrying" >&2
    exit 2
  fi
  echo "Installing missing dependencies (25-minute limit; existing checkout/cache retained)"
  if (cd "$checkout" && env -i PATH="$PATH" HOME="$work/home" CI=1 BUN_INSTALL_CACHE_DIR="$cache_dir" timeout --kill-after=15s 25m bun install --frozen-lockfile); then
    :
  else
    rc=$?
    echo "BLOCKED: dependency installation failed or timed out (exit $rc); retry with the same checkout" >&2
    exit "$rc"
  fi
  printf '%s\n' "$install_identity" > "$install_marker"
fi
probe=$(mktemp --suffix=.ts "$checkout/packages/sdk/test/sofie-probe-XXXXXX")
if (( coding )); then
  cp -- "$root/research/phase-0/coding_pilot_probe.ts" "$probe"
  run_isolated /bin/bash -euo pipefail -c '
    cd "$1/packages/sdk"
    timeout --kill-after=10s 300s bun run "$2" "$3" "$4" "$5" "$6"
  ' bash "$checkout" "$probe" "$relay_socket" "$live_model" "$coding_workspace" "$coding_manifest"
  exit 0
fi
if (( live )); then
  cp -- "$root/research/phase-0/live_sdk_probe.ts" "$probe"
  # No real API key is passed into this namespace. The pathname Unix socket is
  # the sole intended inference route; the outer relay enforces upstream limits.
  run_isolated /bin/bash -euo pipefail -c '
    cd "$1/packages/sdk"
    timeout --kill-after=10s 180s bun run "$2" "$3" "$4"
  ' bash "$checkout" "$probe" "$relay_socket" "$live_model"
  exit 0
fi
cp -- "$root/research/phase-0/sdk_probe.ts" "$probe"
# Only loopback is available inside the namespace. The host environment is cleared.
run_isolated /bin/bash -euo pipefail -c '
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
