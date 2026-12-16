# P0.4b — Live SOFIE + OpenCode SDK smoke

Status: implementation committed and read back, runtime tests NOT RUN. This follows the successful mock SDK smoke and 40/40 direct API smoke cases. It is not the original OpenCode baseline, a benchmark, or production isolation certification.

## Run from SOFIE-HARNESS

```bash
git pull origin main
python3 research/phase-0/live_sdk_relay.py --self-test
python3 research/phase-0/live_sdk_relay.py --model sofie-code-0
python3 research/phase-0/live_sdk_relay.py --model sofie-think-0
```

Run sequentially, only with authorized quota and the correct temporary/scoped model key. The coordinator uses the already installed pinned checkout at ~/sofie-opencode-v2.5.1 (override with --checkout). It does not clone or install in live mode. It invokes the existing sudo-network-namespace preflight and privilege drop; do not sudo the entire coordinator. The API key is prompted without echo in the outer Python relay process, not supplied to the SDK, command arguments, configuration, or Git. If prerequisites fail, stop. Keep real repositories, credentials and other sensitive data out of this disposable research environment.

## Design and acceptance

1. Python relay accepts requests through a private filesystem Unix socket and only forwards the fixed HTTPS Chat Completions endpoint with the selected SOFIE alias. TLS verification, no redirects/proxies, no SDK-provided headers, at most four upstream attempts, requested output cap 512, body/response size bounds, and only the synthetic probe_add tool advertised. The relay checks returned aliases but cannot verify exact weights/quantization.
2. The SDK stays in the existing loopback-only network namespace; its fetch override only accepts the synthetic provider URL and sends it over the Unix socket using Bun fetch's unix option. Other fetch routes are denied. This is IP network isolation plus a restricted intended relay, not a full filesystem, process, IPC or tenant sandbox. The SDK process remains the normal user; the relay is the same user. Do not assume the API credential is protected from arbitrary hostile same-UID processes. No shell/file/network agent tools are authorized in this fixture; the session uses blanket deny then explicit probe_add allow. No real files or external actions are part of the task.
3. A synthetic stateless request must return SOFIE_READY. Then the live agent must call probe_add with exactly a=17 and b=25, execute once, obtain an independently computed 42, produce durable tool success, return exactly 42 and end successfully. The relay summary must show successful bounded requests and a tool-feedback request. No false success on missing/failed evidence.
4. Logs contain event types, roles, alias checks, request counts and timings, not raw bodies, headers or credentials. Relay buffers bounded SSE responses before returning them; observed latency is NOT true streaming latency or suitable for performance baseline. No automatic model switch. Timeout is 180 seconds for the isolated SDK execution; upstream socket timeout is 45 seconds (not a complete request deadline).

Sources at pinned OpenCode commit d98c6c183c72d0f9aa66108721b2a27c04936df2: server AppOptions.fetch, util effect app-node-platform fetch layer, core permission/policy last-match-wins rules, tool/runtime direct registration. Bun documented Unix socket fetch: https://bun.com/guides/http/fetch-unix. The exact integration path and native wire compatibility must be verified on the installed Bun/OpenCode versions.

## Current verification boundary

Five Python unit tests authored (output bound, wrong model, tool filter, unknown fields, returned identity); not independently executed in this turn. Run --self-test before live requests. No live SDK probe, shell syntax test or TypeScript typecheck executed in this turn. Source readback verified for relay 91b5094d1366e6e5d3b0267f5100949cc264d467, SDK probe 0017558c1b0d6d6fba6fccaaf554ff5572702f14, runner c1745be9a0d00410a90e4dac1559a319618daa3a. Runtime success remains UNKNOWN until actual terminal evidence. Existing 7/7 mock SDK and 40/40 direct live results do not establish this new probe passes.

Expected success: L01-catalog-workspace, L01-catalog-global, L02-live-inference, L03-live-tool-round-trip and live_sdk_summary PASS. Record any nonzero exit, denied relay request, timeout or incomplete result; do not weaken the guard to obtain PASS. If API quota is insufficient, defer the live invocation.
