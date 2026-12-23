import { toolResultFromOpenAiGlobals } from "./live-workspace-utils"

type JsonRecord = Record<string, unknown>
export function inlineTerminalResultFromGlobals(globals: unknown): JsonRecord | null {
  const result = toolResultFromOpenAiGlobals(globals)
  if (result) return result
  if (!globals || typeof globals !== "object") return null
  const output = (globals as JsonRecord).toolOutput
  if (!output || typeof output !== "object" || Array.isArray(output)) return null
  const hint = output as JsonRecord
  if (!hint.live_id && !hint.session_id && !hint.machine) return null
  return { structuredContent: hint }
}

export function inlineTerminalReconnectArguments(hint: JsonRecord): JsonRecord {
  const args: JsonRecord = {surface: "terminal"}
  for (const key of ["machine", "cwd", "live_id", "session_id"]) {
    if (typeof hint[key] === "string" && hint[key]) args[key] = hint[key]
  }
  return args
}
