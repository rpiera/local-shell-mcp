import { expect, test } from "bun:test"
import { inlineTerminalResultFromGlobals, inlineTerminalReconnectArguments } from "./terminal-inline-utils"

test("restores initial terminal result even when the host only provides toolOutput", () => {
  const hint = { live_id: "live", session_id: "session", machine: "worker", cwd: "." }
  expect(inlineTerminalResultFromGlobals({ toolOutput: hint })).toEqual({ structuredContent: hint })
})

test("preserves protected MCP result envelope from OpenAI globals", () => {
  const hidden = { "local-shell-mcp/live": {token:"test-token"} }
  const hint = { machine:"worker",live_id:"live" }
  expect(inlineTerminalResultFromGlobals({toolResponseMetadata:{mcp_tool_result:{_meta:hidden}},toolOutput:hint})).toEqual({_meta:hidden,structuredContent:hint})
})

test("reconnect never guesses local when the app has not received a machine", () => {
  expect(inlineTerminalReconnectArguments({})).toEqual({surface:"terminal"})
  expect(inlineTerminalReconnectArguments({session_id:"s",machine:"worker",cwd:"."})).toEqual({surface:"terminal",session_id:"s",machine:"worker",cwd:"."})
})
