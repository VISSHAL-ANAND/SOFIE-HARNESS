// P0.4b: synthetic live SDK smoke. Only the external relay has a real credential.
import assert from "node:assert/strict"
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { OpenCode } from "../src"

const [socket, modelID] = process.argv.slice(2)
assert(socket && ["sofie-code-0", "sofie-think-0"].includes(modelID), "invalid live arguments")
const baseURL = "http://127.0.0.1:8765/v1"
const model = { providerID: "sofie-live", id: modelID }
const root = await mkdtemp(join(tmpdir(), "sofie-live-sdk-"))
const workspace = join(root, "workspace")
const config = join(root, "config")
const calls: Array<{ sessionID: string; a: number; b: number }> = []
const pass = (probe: string) => console.log(JSON.stringify({ probe, status: "PASS" }))
let sdk: OpenCode.Interface | undefined
let denied = 0
try {
  await mkdir(workspace)
  await mkdir(config)
  const configFile = join(config, "opencode.json")
  await writeFile(configFile, JSON.stringify({
    model: `sofie-live/${modelID}`,
    providers: { "sofie-live": {
      package: "@opencode/ai/providers/openai-compatible",
      settings: { baseURL, apiKey: "relay-placeholder" },
      models: { [modelID]: { capabilities: { tools: true }, limit: { output: 512 } } },
    } },
    experimental: { full_codemode: false, codemode_agents: false, machine_relays: false },
  }))
  const plugin: NonNullable<OpenCode.CreateOptions["plugins"]>[number] = {
    id: "sofie-live-synthetic-add",
    async setup(ctx) {
      const registration = await ctx.tool.transform(editor => {
        editor.add({
          name: "probe_add",
          description: "Add two integers. Synthetic smoke test only.",
          options: { codemode: false },
          input: { type: "object", properties: { a: { type: "integer" }, b: { type: "integer" } },
            required: ["a", "b"], additionalProperties: false },
          async execute(input, context) {
            const { a, b } = input as { a: number; b: number }
            assert(Number.isInteger(a) && Number.isInteger(b) && a === 17 && b === 25, "unexpected synthetic arguments")
            calls.push({ sessionID: context.sessionID, a, b })
            assert(calls.length === 1, "duplicate synthetic tool execution")
            return { content: String(a + b) }
          },
        })
      })
      return () => registration.dispose()
    },
  }
  sdk = await OpenCode.create({
    config: { directory: config, project: false, claude: false, file: configFile },
    instructions: { claude: false },
    models: { fetch: false },
    fs: { filewatcher: false, fff: false },
    database: { path: join(root, "sessions.sqlite") },
    events: { persist: true },
    plugins: [plugin],
    fetch: async (input, init) => {
      const req = new Request(input, init)
      if (req.url !== baseURL + "/chat/completions" || req.method !== "POST") {
        denied++
        return new Response("Research endpoint blocked", { status: 403 })
      }
      const body = await req.text()
      if (body.length > 131072) return new Response("Research request too large", { status: 413 })
      // Reconstruct rather than forwarding SDK headers/options. Relay supplies real auth.
      return fetch(baseURL + "/chat/completions", {
        unix: socket, method: "POST", body, redirect: "error",
        headers: { "Content-Type": "application/json" },
        signal: req.signal,
      })
    },
  })
  for (const [label, directory] of [["workspace", workspace], ["global", config]] as const) {
    const deadline = Date.now() + 30000
    while (true) {
      const result = await sdk.model.list({ location: { directory } })
      if (result.data.some(m => m.providerID === model.providerID && m.id === model.id)) break
      assert(Date.now() < deadline, "live catalog readiness timeout")
      await new Promise(resolve => setTimeout(resolve, 100))
    }
    pass("L01-catalog-" + label)
  }
  const generated = await sdk.experimental.generate.text({ model, prompt: "Reply with exactly SOFIE_READY and nothing else." })
  assert.equal(generated.text.trim(), "SOFIE_READY")
  pass("L02-live-inference")
  const session = await sdk.sessions.create({
    location: { directory: workspace }, model, title: "Synthetic live probe", agent: "build",
    permissions: [{ action: "*", resource: "*", effect: "deny" },
                  { action: "probe_add", resource: "*", effect: "allow" }],
  })
  await sdk.sessions.prompt({ sessionID: session.id, text: "Call probe_add with a=17 and b=25 exactly once. After receiving the tool result, reply exactly 42 and nothing else." })
  let finished = false
  let final = false
  let toolOK = false
  const ids = new Set<string>()
  for await (const event of sdk.experimental.session.log({ sessionID: session.id, follow: true })) {
    console.log(JSON.stringify({ event: event.type }))
    if (event.type === "session.tool.input.started") {
      assert.equal(event.data.name, "probe_add", "unexpected tool")
      ids.add(event.data.id)
    }
    if (event.type === "session.tool.success" && ids.has(event.data.id)) toolOK = true
    if (event.type === "session.text.ended" && toolOK) final = event.data.text.trim() === "42"
    if (event.type === "session.tool.failed" || event.type === "session.execution.failed" ||
        event.type === "session.execution.interrupted") throw new Error("session or tool failed")
    if (event.type === "session.execution.succeeded") { finished = true; break }
  }
  console.log(JSON.stringify({ probe: "L03-diagnostic", finished, toolOK, final, calls: calls.length, blockedFetches: denied }))
  assert(finished && toolOK && final && ids.size === 1, "live agent feedback incomplete")
  assert.deepEqual(calls, [{ sessionID: session.id, a: 17, b: 25 }])
  pass("L03-live-tool-round-trip")
} catch {
  console.log(JSON.stringify({ probe: "live-sdk", status: "FAIL_OR_UNKNOWN", blockedFetches: denied }))
  process.exitCode = 1
} finally {
  try { await sdk?.close() } finally { await rm(root, { recursive: true, force: true }) }
}
