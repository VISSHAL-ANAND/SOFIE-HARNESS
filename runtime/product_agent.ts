// Phase 1 product adapter: native file tools, explicit output scope, no shell.
import assert from "node:assert/strict"
import { mkdtemp, mkdir, readFile, writeFile, rm } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { OpenCode } from "../src"

const [socket, modelID, workspace, manifestPath] = process.argv.slice(2)
assert(socket && workspace && manifestPath && ["sofie-code-0", "sofie-think-0"].includes(modelID))
const fixture = JSON.parse(await readFile(manifestPath, "utf8")) as { prompt: string; files: string[]; write_files: string[] }
assert(workspace === "/tmp/sofie-product")
assert(fixture.files.length > 0 && fixture.files.length <= 12 && new Set(fixture.files).size === fixture.files.length)
assert(fixture.files.every(f => f.length <= 180 && f.split("/").length <= 8 &&
  f.split("/").every(p => /^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$/.test(p)) &&
  /\.(py|js|jsx|ts|tsx|go|rs|java|c|h|cpp|hpp|md|html|css)$/i.test(f)))
assert(Array.isArray(fixture.write_files) && fixture.write_files.length > 0 &&
  new Set(fixture.write_files).size === fixture.write_files.length &&
  fixture.write_files.every(f => fixture.files.includes(f)))
const writable = new Set(fixture.write_files)
const model = { providerID: "sofie-live", id: modelID }
const baseURL = "http://127.0.0.1:8765/v1"
const root = await mkdtemp(join(tmpdir(), "sofie-coding-pilot-"))
let sdk: OpenCode.Interface | undefined
let denied = 0, toolCalls = 0, toolFailures = 0
try {
  const config = join(root, "config")
  await mkdir(config)
  const file = join(config, "opencode.json")
  await writeFile(file, JSON.stringify({
    model: `sofie-live/${modelID}`,
    providers: { "sofie-live": {
      package: "@opencode/ai/providers/openai-compatible",
      settings: { baseURL, apiKey: "relay-placeholder" },
      models: { [modelID]: { capabilities: { tools: true }, limit: { output: 4096 } } },
    } },
    experimental: { full_codemode: false, codemode_agents: false, machine_relays: false },
  }))
  // Permission rules filter actions, not necessarily individual tool names.
  // Keep native tool implementations and schemas; narrow only this pilot's
  // advertised request catalog before serialization. Relay still rejects
  // any unexpected tool or path independently.
  const allowed = new Set(["read", "edit", "write"])
  const guard: NonNullable<OpenCode.CreateOptions["plugins"]>[number] = {
    id: "sofie-product-catalog-guard",
    async setup(ctx) {
      const registration = await ctx.session.hook("context", request => {
        const before = Object.keys(request.tools)
        for (const name of before) {
          if (!allowed.has(name)) delete request.tools[name]
        }
        const after = Object.keys(request.tools)
        console.log(JSON.stringify({ kind: "coding_catalog", originalCount: before.length,
          retained: after.filter(name => allowed.has(name)), removedCount: before.length - after.length }))
      })
      return () => registration.dispose()
    },
  }
  sdk = await OpenCode.create({
    config: { directory: config, project: false, claude: false, file },
    instructions: { claude: false },
    models: { fetch: false },
    fs: { filewatcher: false, fff: false },
    database: { path: join(root, "session.sqlite") },
    events: { persist: true },
    plugins: [guard],
    fetch: async (input, init) => {
      const req = new Request(input, init)
      if (req.url !== baseURL + "/chat/completions" || req.method !== "POST") {
        denied++
        return new Response("Research endpoint blocked", { status: 403 })
      }
      const body = await req.text()
      if (body.length > 131072) return new Response("Research request too large", { status: 413 })
      return fetch(baseURL + "/chat/completions", { unix: socket, method: "POST", body,
        redirect: "error", headers: { "Content-Type": "application/json" }, signal: req.signal })
    },
  })
  const deadline = Date.now() + 30000
  while (true) {
    const result = await sdk.model.list({ location: { directory: workspace } })
    if (result.data.some(m => m.providerID === model.providerID && m.id === model.id)) break
    assert(Date.now() < deadline, "catalog readiness timeout")
    await new Promise(resolve => setTimeout(resolve, 100))
  }
  const permissions: Array<{ action: string; resource: string; effect: "allow" | "deny" }> =
    [{ action: "*", resource: "*", effect: "deny" }]
  for (const name of fixture.files) {
    permissions.push({ action: "read", resource: name, effect: "allow" })
    if (writable.has(name)) permissions.push({ action: "edit", resource: name, effect: "allow" })
  }
  const session = await sdk.sessions.create({ location: { directory: workspace }, model,
    title: "SOFIE product build", agent: "build", permissions })
  await sdk.sessions.prompt({ sessionID: session.id, text: fixture.prompt +
    "\nApproved read paths: " + fixture.files.join(", ") + ". Approved write/edit paths: " + fixture.write_files.join(", ") + ". Preserve every read-only file and unrelated behavior. Inspect relevant existing content before changes. Use relative file names. Write or edit one file per tool call; keep code compact and avoid verbose prose before tool calls. No shell, network or additional files. Do not run the code. The output is an unverified candidate for review. Finish when done." })
  let finished = false
  for await (const event of sdk.experimental.session.log({ sessionID: session.id, follow: true })) {
    if (event.type === "session.tool.input.started") {
      assert(["read", "edit", "write"].includes(event.data.name), "unexpected tool")
      toolCalls++
    }
    if (event.type === "session.tool.failed") {
      toolFailures++
      console.log(JSON.stringify({ kind: "coding_tool_failure", errorType: event.data.error.type }))
    }
    if (event.type === "session.execution.failed" || event.type === "session.execution.interrupted") throw Error("execution failed")
    if (event.type === "session.execution.succeeded") { finished = true; break }
  }
  assert(finished && toolCalls > 0, "no completed tool work")
  console.log(JSON.stringify({ kind: "coding_sdk", status: "COMPLETED", toolCalls, toolFailures, blockedFetches: denied }))
} catch {
  console.log(JSON.stringify({ kind: "coding_sdk", status: "FAILED_OR_UNKNOWN", toolCalls, toolFailures, blockedFetches: denied }))
  process.exitCode = 1
} finally {
  try { await sdk?.close() } finally { await rm(root, { recursive: true, force: true }) }
}
