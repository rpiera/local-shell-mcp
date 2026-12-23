import { App, applyDocumentTheme } from "@modelcontextprotocol/ext-apps"
import { FitAddon } from "@xterm/addon-fit"
import { Terminal } from "@xterm/xterm"
import { inlineTerminalResultFromGlobals, inlineTerminalReconnectArguments } from "./terminal-inline-utils"
import { liveWorkspaceResumeHintFromOpenAiGlobals, liveWorkspaceWidgetStateWithHint } from "./live-workspace-utils"

/* The terminal is a first-class MCP App view, not a remote iframe.
 * Terminal traffic uses exactly the same per-identity LiveChannel bearer
 * and existing /ui/ws/shell endpoint as the proven Live Workspace.
 */
type RpcObject = Record<string, unknown>
type TerminalSession = { session_id: string; backend?: string; machine?: string }
type LiveConfig = { token: string; apiBase: string; uiPath: string; machine: string; cwd: string; liveId: string; sessionId: string }

const app = new App(
  { name: "local-shell-mcp-inline-terminal", version: "0.1.0" },
  { availableDisplayModes: ["inline", "fullscreen"] },
)
const root = document.createElement("main")
root.className = "terminal-app"
root.innerHTML = `
  <header class="toolbar">
    <span class="dot" id="connection-dot"></span>
    <strong>Terminal</strong>
    <span class="label" id="machine-name">local</span>
    <select id="terminal-session" aria-label="Persistent terminal"></select>
    <button id="new-session" type="button">+ New</button>
    <button id="reconnect" type="button">Reconnect</button>
    <button id="expand" type="button" title="Expand terminal">⤢</button>
  </header>
  <div id="console" role="region" aria-label="Interactive remote terminal"></div>
  <form id="command-form" autocomplete="off">
    <label for="command-input">$</label>
    <input id="command-input" placeholder="Write a command (Enter to send)" autocapitalize="off" spellcheck="false"/>
    <button type="submit">Send</button>
  </form>
  <footer><span id="status">Connecting to Terminal…</span><span id="dimensions"></span></footer>
`
document.body.append(root)

let cfg: LiveConfig | null = null
let terminal: Terminal | null = null
let fit: FitAddon | null = null
let socket: WebSocket | null = null
let selectedSession = ""
let reconnectTimer: number | null = null
let currentGeneration = 0
let disposed = false
let resizeObserver: ResizeObserver | null = null

const $ = <T extends HTMLElement>(id: string): T => document.getElementById(id) as T
function state(message: string, tone: "ready" | "error" | "waiting" = "waiting") {
  $("status").textContent = message
  $("connection-dot").className = `dot ${tone}`
}
function quoted(value: string) {
  return value.replace(/[&<>"']/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c] || c))
}
function bearerProtocol(token: string) {
  const bytes = new TextEncoder().encode(token)
  let binary = ""
  for (const b of bytes) binary += String.fromCharCode(b)
  return "bearer." + btoa(binary).replaceAll("+","-").replaceAll("/","_").replace(/=+$/,"")
}
async function api<T>(path: string, data?: unknown): Promise<T> {
  if (!cfg) throw new Error("Live credentials unavailable")
  const headers: Record<string,string> = { Authorization: "Bearer " + cfg.token }
  if (data !== undefined) headers["Content-Type"] = "application/json"
  const res = await fetch(new URL(path,cfg.apiBase.endsWith("/") ? cfg.apiBase : cfg.apiBase + "/"),{
    method: data === undefined ? "GET" : "POST", headers,
    body: data === undefined ? undefined : JSON.stringify(data),
    credentials:"omit", cache:"no-store"
  })
  const body = await res.json()
  if (!res.ok || body.ok===false) throw new Error(String(body.message||body.detail||"HTTP "+res.status))
  return (body.data ?? body) as T
}
function showError(e: unknown) { state(e instanceof Error ? e.message : String(e),"error") }
function resizeTerminal() {
  if (!terminal||!fit) return
  try { fit.fit() } catch { return }
  $("dimensions").textContent = `${terminal.cols}×${terminal.rows}`
  if (socket?.readyState===WebSocket.OPEN)
    socket.send(JSON.stringify({ type:"resize", cols:terminal.cols, rows:terminal.rows }))
}
function disconnect() {
  if (reconnectTimer!==null) { clearTimeout(reconnectTimer); reconnectTimer=null }
  const prev=socket; socket=null
  if (prev) { prev.onclose=null; prev.close() }
}
function connectShell() {
  if (!cfg||!selectedSession||!terminal||disposed) return
  disconnect()
  const generation=++currentGeneration
  terminal.clear()
  terminal.writeln(`\x1b[35mConnecting to ${cfg.machine} / ${selectedSession}…\x1b[0m`)
  const base=new URL(cfg.apiBase)
  const ws=new URL(cfg.uiPath.replace(/\/$/,"") + "/ws/shell",base)
  ws.protocol=base.protocol==="https:"?"wss:":"ws:"
  ws.searchParams.set("machine",cfg.machine)
  ws.searchParams.set("session_id",selectedSession)
  ws.searchParams.set("cols",String(terminal.cols))
  ws.searchParams.set("rows",String(terminal.rows))
  const conn=new WebSocket(ws,["lsm-ui",bearerProtocol(cfg.token)])
  conn.binaryType="arraybuffer"
  socket=conn
  state("Connecting…")
  conn.onopen=()=>{
    if (socket!==conn||generation!==currentGeneration) return
    state("Connected","ready");resizeTerminal()
  }
  conn.onmessage=async e=>{
    if (socket!==conn||!terminal||generation!==currentGeneration) return
    if (e.data instanceof ArrayBuffer) terminal.write(new Uint8Array(e.data))
    else if (e.data instanceof Blob) terminal.write(new Uint8Array(await e.data.arrayBuffer()))
    else terminal.write(String(e.data))
  }
  conn.onclose=e=>{
    if (socket!==conn||disposed||generation!==currentGeneration) return
    socket=null
    state(e.reason||"Terminal disconnected","error")
    if (reconnectTimer===null)
      reconnectTimer=window.setTimeout(()=>{
        reconnectTimer=null
        void recoverCurrent().catch(showError)
      },2500)
  }
  conn.onerror=()=>{if(socket===conn)state("Connection error","error")}
}
function initTerminal() {
  if (terminal) return
  terminal=new Terminal({
    // Native PTY output must preserve carriage-return semantics.
    convertEol:false,cursorBlink:true,cursorStyle:"bar",
    fontSize:13,lineHeight:1.2,scrollback:8000,
    fontFamily:"'JetBrains Mono','Cascadia Code',Consolas,monospace",
    theme:{background:"#101722",foreground:"#e6edf7",cursor:"#89b9ff",selectionBackground:"#42658e",
      black:"#101722",red:"#ff7087",green:"#91d7a1",yellow:"#e8c56b",
      blue:"#8bbcff",magenta:"#bf9dff",cyan:"#84ddd5",white:"#e6edf7",
      brightBlack:"#68778e",brightRed:"#ff91a2",brightGreen:"#b2e5c0",
      brightYellow:"#f5d587",brightBlue:"#abd0ff",brightMagenta:"#d2b8ff",
      brightCyan:"#a2e9e3",brightWhite:"#fff"}
  })
  fit=new FitAddon();terminal.loadAddon(fit)
  terminal.open($("console"))
  terminal.onData(text=>{if (socket?.readyState===WebSocket.OPEN) socket.send(new TextEncoder().encode(text))})
  resizeObserver = new ResizeObserver(()=>requestAnimationFrame(resizeTerminal))
  resizeObserver.observe($("console"))
  requestAnimationFrame(resizeTerminal)
}
async function refreshSessions() {
  if (!cfg||disposed)return
  const response=await api<{machine:string;sessions:TerminalSession[]}>(`/api/ui/terminals?machine=${encodeURIComponent(cfg.machine)}`)
  const sessions=response.sessions||[]
  if (!sessions.some(s=>s.session_id===selectedSession)) selectedSession=sessions[0]?.session_id||""
  const select=$<HTMLSelectElement>("terminal-session")
  select.innerHTML=sessions.map(s=>`<option value="${quoted(s.session_id)}">${quoted(s.session_id)}</option>`).join("")
  select.value=selectedSession
  if (selectedSession)connectShell()
  else{disconnect();terminal?.writeln("No persistent terminals. Select + New to start one.");state("No terminal yet")}
}
async function createSession() {
  if (!cfg)return
  const res=await api<{session_id:string}>("/api/ui/terminals/start",{
    machine:cfg.machine,cwd:cfg.cwd,name:"MCP App · "+cfg.machine
  })
  selectedSession=res.session_id
  await refreshSessions()
}
type OpenAiWindow = Window & { openai?: unknown }
let bridgeReady = false
let pendingResult: unknown | null = null
let processing = false
let initialTimer: number | null = null

function openAiGlobals(): unknown {
  return (window as OpenAiWindow).openai
}

function saveHint() {
  if (!cfg?.liveId) return
  const globals = openAiGlobals()
  if (!globals || typeof globals !== "object") return
  const setter = (globals as {setWidgetState?: (state: RpcObject) => unknown}).setWidgetState
  if (typeof setter !== "function") return
  try {
    void Promise.resolve(setter.call(globals, liveWorkspaceWidgetStateWithHint(globals, {
      live_id: cfg.liveId, session_id: cfg.sessionId, machine: cfg.machine, cwd: cfg.cwd,
    }))).catch(()=>{})
  } catch { /* The host may not implement widget state. */ }
}

function handleGlobals(globals: unknown): boolean {
  const result = inlineTerminalResultFromGlobals(globals)
  if (!result) return false
  queueResult(result)
  return true
}

function onOpenAiGlobalsChanged(event: Event) {
  const detail = (event as CustomEvent<{globals?: unknown}>).detail
  handleGlobals(detail?.globals ?? openAiGlobals())
}

async function activateFromResult(result: any, forceReconnect = false) {
  if (disposed) return
  const body=(result?.structuredContent||{}) as RpcObject
  const hidden=(result?._meta?.["local-shell-mcp/live"]||{}) as RpcObject
  let token=forceReconnect?"":String(hidden.token||"")
  let apiBase=String(hidden.apiBase||body.api_base||"")
  let liveId=String(hidden.liveId||body.live_id||cfg?.liveId||"")
  let sessionId=String(body.session_id||cfg?.sessionId||"")
  let machine=String(body.machine||cfg?.machine||"")
  let cwd=String(body.cwd||cfg?.cwd||".")
  let uiPath=String(hidden.uiPath||body.ui_path||"/ui")
  if(!token||!apiBase) {
    if (!bridgeReady) throw new Error("Waiting for authorization from ChatGPT…")
    state("Authorizing terminal…")
    const restored=await app.callServerTool({
      name:"live_workspace_reconnect",
      arguments:inlineTerminalReconnectArguments({machine, cwd, live_id:liveId, session_id:sessionId})
    })
    if(restored.isError) {
      const message=restored.content.find(item=>item.type==="text")
      throw new Error(message?.type==="text"?message.text:"Could not authorize terminal")
    }
    const h=(restored._meta?.["local-shell-mcp/live"]||{}) as RpcObject
    const b=(restored.structuredContent||{}) as RpcObject
    token=String(h.token||"");apiBase=String(h.apiBase||b.api_base||apiBase)
    uiPath=String(h.uiPath||b.ui_path||uiPath)
    liveId=String(h.liveId||b.live_id||liveId);sessionId=String(b.session_id||sessionId)
    machine=String(b.machine||machine);cwd=String(b.cwd||cwd)
  }
  if(!token||!apiBase||!machine)throw new Error("MCP App host did not provide terminal access credentials")
  if (disposed) return
  const changed=!cfg||cfg.machine!==machine||cfg.token!==token||cfg.liveId!==liveId
  cfg={token,apiBase,uiPath,machine,cwd,liveId,sessionId}
  $("machine-name").textContent=machine
  initTerminal()
  saveHint()
  if(changed||forceReconnect||!selectedSession) await refreshSessions()
}

async function recoverCurrent() {
  if (disposed) return
  if (cfg) {
    const {machine,cwd,liveId,sessionId,apiBase,uiPath}=cfg
    await activateFromResult({structuredContent:{machine,cwd,live_id:liveId,session_id:sessionId,api_base:apiBase,ui_path:uiPath}},true)
    return
  }
  const fromGlobals=inlineTerminalResultFromGlobals(openAiGlobals())
  const hint=liveWorkspaceResumeHintFromOpenAiGlobals(openAiGlobals())||{}
  await activateFromResult(fromGlobals||{structuredContent:hint})
}

function queueResult(result: unknown) {
  if (disposed) return
  pendingResult=result
  if (!bridgeReady||processing) return
  void drainResults()
}

async function drainResults() {
  if (processing||disposed) return
  processing=true
  try {
    while (pendingResult&&!disposed) {
      const result=pendingResult
      pendingResult=null
      try { await activateFromResult(result) } catch (e) { showError(e) }
    }
  } finally { processing=false }
}

app.ontoolresult=result=>queueResult(result)
window.addEventListener("openai:set_globals",onOpenAiGlobalsChanged)
app.onhostcontextchanged=context=>{
  if(context?.theme==="dark"||context?.theme==="light")applyDocumentTheme(context.theme)
}
app.onteardown=async()=>{disposed=true;if(initialTimer!==null)clearTimeout(initialTimer);window.removeEventListener("openai:set_globals",onOpenAiGlobalsChanged);disconnect();resizeObserver?.disconnect();terminal?.dispose();terminal=null;return{}}
$<HTMLSelectElement>("terminal-session").addEventListener("change",e=>{
  selectedSession=(e.target as HTMLSelectElement).value;connectShell()
})
$("reconnect").addEventListener("click",()=>{void recoverCurrent().catch(showError)})
$("new-session").addEventListener("click",()=>{void createSession().catch(showError)})
$("expand").addEventListener("click",()=>{void app.requestDisplayMode({mode:"fullscreen"}).catch(showError)})
$<HTMLFormElement>("command-form").addEventListener("submit",e=>{
  e.preventDefault()
  const input=$<HTMLInputElement>("command-input")
  if (!input.value.trim())return
  if(socket?.readyState===WebSocket.OPEN)socket.send(new TextEncoder().encode(input.value+"\r"))
  else state("Connect a terminal first","error")
  input.value=""
})
void(async()=>{
  try{
    // Do not lose an early tool-result event while the app bridge initializes.
    initTerminal()
    handleGlobals(openAiGlobals())
    await app.connect()
    if (disposed) return
    bridgeReady=true
    const theme=app.getHostContext()?.theme
    if(theme==="dark"||theme==="light")applyDocumentTheme(theme)
    if (!pendingResult)handleGlobals(openAiGlobals())
    if(pendingResult)await drainResults()
    else if(!cfg) {
      initialTimer=window.setTimeout(()=>{
        initialTimer=null
        if(!cfg&&!processing&&!disposed)void recoverCurrent().catch(showError)
      },500)
    }
  }catch(e){showError(e)}
})()
