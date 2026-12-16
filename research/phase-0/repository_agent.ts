// Repository pilot: native OpenCode tools in a dedicated Docker sandbox.
import assert from "node:assert/strict"
import { mkdtemp, mkdir, readFile, writeFile, rm } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { OpenCode } from "../src"

const [socket, modelID, workspace, manifestPath] = process.argv.slice(2)
assert(socket && workspace && manifestPath && ["sofie-code-0", "sofie-think-0"].includes(modelID))
const fixture = JSON.parse(await readFile(manifestPath, "utf8")) as { prompt: string; mode: "preflight" | "live" }
assert(typeof fixture.prompt === "string" && ["preflight", "live"].includes(fixture.mode))
assert(workspace === "/testbed")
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
      models: { [modelID]: { capabilities: { tools: true }, limit: { output: 2048 } } },
    } },
    experimental: { full_codemode: false, codemode_agents: false, machine_relays: false },
  }))
  // Permission rules filter actions, not necessarily individual tool names.
  // Keep native tool implementations and schemas; narrow only this pilot's
  // advertised request catalog before serialization. Relay still rejects
  // any unexpected tool or path independently.
  const allowed = new Set(["read", "edit", "write", "glob", "grep", "shell"])
  const guard: NonNullable<OpenCode.CreateOptions["plugins"]>[number] = {
    id: "sofie-repository-catalog-guard",
    async setup(ctx) {
      const registration = await ctx.session.hook("context", request => {
        const before = Object.keys(request.tools)
        for (const name of before) {
          if (!allowed.has(name)) delete request.tools[name]
        }
        const after = Object.keys(request.tools)
        console.log(JSON.stringify({ kind: "repository_catalog", originalCount: before.length,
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
  for (const action of ["read", "edit", "glob", "grep", "shell"]) {
    permissions.push({ action, resource: "*", effect: "allow" })
  }
  permissions.push({ action: "external_directory", resource: "*", effect: "deny" })
  const session = await sdk.sessions.create({ location: { directory: workspace }, model,
    title: "Repository coding pilot", agent: "build", permissions })
  await sdk.sessions.prompt({ sessionID: session.id, text: fixture.prompt +
    "\nWork only inside /testbed. Use native tools and foreground shell commands to inspect, edit, and run existing repository tests. No network or outside resources. Do not access the relay directly. Finish when done; a separate evaluator grades the patch." })
  let finished = false
  for await (const event of sdk.experimental.session.log({ sessionID: session.id, follow: true })) {
    if (event.type === "session.tool.input.started") {
      assert(allowed.has(event.data.name), "unexpected tool")
      toolCalls++
    }
    if (event.type === "session.tool.failed") {
      toolFailures++
      console.log(JSON.stringify({ kind: "repository_tool_failure", errorType: event.data.error.type }))
    }
    if (event.type === "session.execution.failed" || event.type === "session.execution.interrupted") throw Error("execution failed")
    if (event.type === "session.execution.succeeded") { finished = true; break }
  }
  assert(finished && toolCalls > 0, "no completed tool work")
  console.log(JSON.stringify({ kind: "repository_sdk", status: "COMPLETED", toolCalls, toolFailures, blockedFetches: denied }))
} catch {
  console.log(JSON.stringify({ kind: "repository_sdk", status: "FAILED_OR_UNKNOWN", toolCalls, toolFailures, blockedFetches: denied }))
  process.exitCode = 1
} finally {
  try { await sdk?.close() } finally { await rm(root, { recursive: true, force: true }) }
}
