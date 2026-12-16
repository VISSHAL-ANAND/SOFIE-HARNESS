// Phase 0 experiment only. Copy into pinned OpenCode packages/sdk/test/ before running.
import assert from "node:assert/strict"
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { OpenCode } from "../src"

const baseURL = "http://127.0.0.1:8765/v1"
const model = { providerID: "sofie-mock", id: "sofie-mock" }
const root = await mkdtemp(join(tmpdir(), "sofie-sdk-probe-"))
const workspace = join(root, "workspace")
const config = join(root, "config")
await mkdir(workspace)
await mkdir(config)
const calls: Array<{ sessionID: string; value: unknown }> = []
const plugin: NonNullable<OpenCode.CreateOptions["plugins"]>[number] = {
  id: "sofie-research-echo",
  async setup(ctx) {
    const registration = await ctx.tool.transform((editor) => {
      editor.add({
        name: "probe_echo",
        description: "Echo the supplied value; research fixture only.",
        // This mock emits a direct function call, not a Code Mode program.
        options: { codemode: false },
        input: { type: "object", properties: { value: { type: "string" } }, required: ["value"], additionalProperties: false },
        async execute(input, context) {
          const value = (input as { value: string }).value
          calls.push({ sessionID: context.sessionID, value })
          return { content: value }
        },
      })
    })
    return () => registration.dispose()
  },
}
const configFile = join(config, "opencode.json")
await writeFile(configFile, JSON.stringify({
  model: "sofie-mock/sofie-mock",
  providers: { "sofie-mock": {
    package: "@opencode/ai/providers/openai-compatible",
    settings: { baseURL, apiKey: "mock-only" },
    models: { "sofie-mock": { capabilities: { tools: true }, limit: { context: 32768, output: 1024 } } },
  } },
}))
const options: OpenCode.CreateOptions = {
  config: { directory: config, project: false, claude: false, file: configFile },
  models: { fetch: false },
  fs: { filewatcher: false },
  database: { path: join(root, "sessions.sqlite") },
  events: { persist: true },
  plugins: [plugin],
}
const pass = (id: string) => console.log(JSON.stringify({ probe: id, status: "PASS" }))
let sdk: OpenCode.Interface | undefined
try {
  sdk = await OpenCode.create(options)
  // Stateless generate.text uses Global.Service.config, not the session workspace.
  // Await both catalogs independently; a visible workspace model alone proves nothing
  // about readiness of the global generation service.
  for (const [label, directory] of [["workspace", workspace], ["global", config]] as const) {
    const deadline = Date.now() + 30000
    while (true) {
      const models = await sdk.model.list({ location: { directory } })
      if (models.data.some((m) => m.providerID === model.providerID && m.id === model.id)) break
      assert(Date.now() < deadline, `mock model not ready in ${label} catalog`)
      await new Promise((resolve) => setTimeout(resolve, 100))
    }
    pass(`E02-catalog-${label}`)
  }
  const selectedDefault = await sdk.model.default({ location: { directory: config } })
  assert.equal(selectedDefault.data?.providerID, model.providerID, "global default provider mismatch")
  assert.equal(selectedDefault.data?.id, model.id, "global default model mismatch")
  pass("E02-default-selection")
  for (const selection of ["explicit", "default"] as const) {
    const result = await sdk.experimental.generate.text({ prompt: "Say ready", ...(selection === "explicit" ? { model } : {}) })
    assert.equal(result.text, "MOCK_READY")
    pass(`E02-http-${selection}`)
  }
  const session = await sdk.sessions.create({ location: { directory: workspace }, model, title: "Mock probe", agent: "build", permissions: [{ action: "probe_echo", resource: "*", effect: "allow" }] })
  const selected = await sdk.sessions.get({ sessionID: session.id })
  assert.equal(selected.id, session.id)
  await sdk.close()
  sdk = undefined
  sdk = await OpenCode.create(options)
  assert.equal((await sdk.sessions.get({ sessionID: session.id })).id, session.id)
  pass("E01-persistence-reopen")
  await sdk.sessions.prompt({ sessionID: session.id, text: "Call probe_echo with value hello, then finish." })
  let finished = false
  let toolSuccess = false
  let finalText = false
  for await (const event of sdk.experimental.session.log({ sessionID: session.id, follow: true })) {
    // Diagnostic fields are limited to this synthetic fixture; never log live prompts or headers.
    const diagnostic: Record<string, unknown> = { event: event.type }
    if (event.type === "session.tool.input.started") diagnostic.tool = event.data.name
    if (event.type === "session.step.ended") diagnostic.finish = event.data.finish
    if (event.type === "session.tool.failed" || event.type === "session.step.failed") diagnostic.errorType = event.data.error.type
    if (event.type === "session.tool.success") {
      toolSuccess = event.data.id === "call_probe" || toolSuccess
      diagnostic.callID = event.data.id
    }
    if (event.type === "session.text.ended") {
      finalText ||= event.data.text.includes("MOCK_TOOL_DONE")
      diagnostic.fixtureText = finalText ? "MOCK_TOOL_DONE" : event.data.text.includes("MOCK_READY") ? "MOCK_READY" : "other"
    }
    console.log(JSON.stringify(diagnostic))
    if (event.type === "session.execution.failed" || event.type === "session.execution.interrupted") throw new Error(event.type)
    if (event.type === "session.execution.succeeded") { finished = true; break }
  }
  console.log(JSON.stringify({ probe: "E03-diagnostic", finished, toolSuccess, finalText, echoCalls: calls.filter((c) => c.sessionID === session.id).length }))
  assert(finished, "session did not reach execution success")
  assert(toolSuccess, "expected durable success for mock call_probe")
  assert(finalText, "expected MOCK_TOOL_DONE following tool result")
  assert.deepEqual(calls.filter((c) => c.sessionID === session.id), [{ sessionID: session.id, value: "hello" }])
  pass("E03-tool-round-trip")
} finally {
  try { await sdk?.close() } finally { await rm(root, { recursive: true, force: true }) }
}
