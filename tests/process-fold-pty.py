"""Real Pi TUI smoke test in a private tmux server; no external model calls or user config changes.
Run: python3 tests/process-fold-pty.py
"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
PI_ROOT = Path(os.environ.get("PI_PACKAGE_ROOT") or subprocess.check_output(["npm", "root", "-g"], text=True).strip())
if not os.environ.get("PI_PACKAGE_ROOT"):
    PI_ROOT /= "@earendil-works/pi-coding-agent"

with tempfile.TemporaryDirectory(prefix="process-fold-pty-") as directory:
    work = Path(directory)
    agent = work / "agent"
    agent.mkdir()
    (agent / "settings.json").write_text(json.dumps({"hideThinkingBlock": True, "quietStartup": True}))
    # Use Pi's own session writer rather than guessing persisted entry fields.
    fixture = r"""
const { SessionManager } = await import(process.env.PI_TEST_ROOT + '/dist/core/session-manager.js');
const sm = SessionManager.create(process.env.PI_TEST_WORK, process.env.PI_TEST_WORK + '/sessions');
let timestamp = Date.now();
const usage = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, totalTokens: 0, cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 } };
const assistant = (content, stopReason = 'toolUse') => sm.appendMessage({ role: 'assistant', content, api: 'anthropic-messages', provider: 'anthropic', model: 'claude-sonnet-4-5', usage, stopReason, timestamp: timestamp++ });
sm.appendMessage({ role: 'user', content: 'process-fold isolated demo', timestamp: timestamp++ });
assistant([{ type: 'thinking', thinking: 'HIDDEN_THINKING_TOKEN' }, { type: 'toolCall', id: 'demo-a', name: 'read', arguments: { path: '/tmp/demo.ts' } }]);
sm.appendMessage({ role: 'toolResult', toolCallId: 'demo-a', toolName: 'read', content: [{ type: 'text', text: 'OUTPUT_A_TOKEN' }], isError: false, timestamp: timestamp++ });
assistant([{ type: 'thinking', thinking: 'SECOND_THINKING_TOKEN' }, { type: 'toolCall', id: 'demo-b', name: 'bash', arguments: { command: 'echo demo' } }]);
sm.appendMessage({ role: 'toolResult', toolCallId: 'demo-b', toolName: 'bash', content: [{ type: 'text', text: 'OUTPUT_B_TOKEN' }], isError: false, timestamp: timestamp++ });
assistant([{ type: 'text', text: 'FINAL_ANSWER_TOKEN' }], 'stop');
console.log(sm.getSessionFile());
"""
    env = {**os.environ, "PI_TEST_ROOT": str(PI_ROOT), "PI_TEST_WORK": str(work)}
    session = subprocess.check_output(["node", "--input-type=module", "-e", fixture], env=env, text=True).strip()
    socket = str(work / "tmux.sock")

    def tmux(*args):
        return subprocess.check_output(["tmux", "-S", socket, *args], text=True, stderr=subprocess.STDOUT)

    def screen():
        return tmux("capture-pane", "-p", "-t", "demo:0.0", "-S", "-200")

    def click_header(number=1):
        # Send the terminal's real SGR mouse press/release protocol, not a component call.
        visible = tmux("capture-pane", "-p", "-t", "demo:0.0").splitlines()
        y = next(index for index, line in enumerate(visible) if re.search(rf"[▸▾] 过程 #{number}\b", line)) + 1
        tmux("send-keys", "-t", "demo:0.0", "-l", f"\x1b[<0;1;{y}M\x1b[<0;1;{y}m")

    def wait_for(predicate, label):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            output = screen()
            if predicate(output):
                return output
            time.sleep(0.1)
        raise AssertionError(f"{label}\n{output}")

    def command(text):
        tmux("send-keys", "-t", "demo:0.0", "-l", text)
        tmux("send-keys", "-t", "demo:0.0", "Enter")

    # A loopback-only OpenAI-compatible stub exercises actual streaming and tool execution.
    # It emits two read calls, then a final answer; no real provider or credentials are used.
    requests = []

    class Stub(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            tool_results = sum(message.get("role") == "tool" for message in body["messages"])
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()

            def chunk(delta, finish=None):
                event = {"id": "local-test", "object": "chat.completion.chunk", "created": 1, "model": "stub", "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
                self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())
                self.wfile.flush()

            pure_thinking = any("PURE_THINKING_DEMO" in str(message.get("content")) for message in body["messages"] if message.get("role") == "user")
            chunk({"role": "assistant"})
            chunk({"reasoning_content": "**PURE_THOUGHT_TOKEN**\n\n- Pure list\n\n`pure_code()`" if pure_thinking else "**LIVE_THINKING_TOKEN**"})
            time.sleep(0.05)
            if pure_thinking:
                chunk({"content": "PURE_FINAL_TOKEN"})
                chunk({}, "stop")
            elif tool_results < 2:
                chunk({"tool_calls": [{"index": 0, "id": f"live-{tool_results}", "type": "function", "function": {"name": "read", "arguments": json.dumps({"path": str(work / "live-input.txt")})}}]})
                chunk({}, "tool_calls")
            else:
                chunk({"content": "LIVE_FINAL_TOKEN"})
                chunk({}, "stop")
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    (work / "live-input.txt").write_text("LIVE_TOOL_OUTPUT_TOKEN\n")
    (agent / "models.json").write_text(json.dumps({"providers": {"process-test": {"baseUrl": f"http://127.0.0.1:{server.server_port}/v1", "api": "openai-completions", "apiKey": "local-dummy-key", "models": [{"id": "stub", "reasoning": True, "contextWindow": 32000, "maxTokens": 1024}]}}}))

    # Both modes must remain usable: fullscreen owns scrolling, regular uses terminal scrollback.
    try:
        for mode in ["fullscreen", "regular"]:
            launch = shlex.join(["pi", "--agent-dir", str(agent), "--session", session, "--no-extensions", "--no-mcp", "--no-skills", "--no-prompt-templates", "--no-context-files", "--offline", "--tui-mode", mode, "-e", str(ROOT / "pi/extensions/process-fold.ts")])
            if mode == "fullscreen":
                tmux("-f", "/dev/null", "new-session", "-d", "-s", "demo", "-x", "120", "-y", "50", "-c", str(work), launch)
            else:
                tmux("respawn-pane", "-k", "-t", "demo:0.0", launch)
            output = wait_for(lambda text: "FINAL_ANSWER_TOKEN" in text and "2 次工具调用" in text, f"{mode}: folded history")
            assert "OUTPUT_A_TOKEN" not in output, output
            assert "HIDDEN_THINKING_TOKEN" not in output, output
            if mode == "fullscreen":
                click_header()
                wait_for(lambda text: "OUTPUT_A_TOKEN" in text and "OUTPUT_B_TOKEN" in text, "fullscreen: mouse expands the whole group")
                click_header()
                wait_for(lambda text: "▸ 过程 #1" in text and "OUTPUT_A_TOKEN" not in text, "fullscreen: same header collapses again")
                assert not (agent / "process-fold.json").exists(), "mouse clicks must not create preferences"
            preference_path = agent / "process-fold.json"
            saved = preference_path.read_bytes() if preference_path.exists() else None
            tmux("send-keys", "-t", "demo:0.0", "M-o")
            wait_for(lambda text: "过程显示设置（全局自动保存）" in text and "折叠过程" in text, f"{mode}: Alt+O opens settings")
            tmux("send-keys", "-t", "demo:0.0", "Escape")
            wait_for(lambda text: "过程显示设置" not in text and "▸ 过程 #1" in text and "OUTPUT_A_TOKEN" not in text, f"{mode}: Escape preserves display")
            assert (preference_path.read_bytes() if preference_path.exists() else None) == saved
            tmux("send-keys", "-t", "demo:0.0", "M-o")
            wait_for(lambda text: "过程显示设置（全局自动保存）" in text and "折叠过程" in text, f"{mode}: reopen settings")
            tmux("send-keys", "-t", "demo:0.0", "Enter", "Down", "Enter")
            wait_for(lambda text: "仅看回答" in text and re.search(r"折叠行数\s+5", text), f"{mode}: menu mode and line changes")
            tmux("send-keys", "-t", "demo:0.0", "Escape")
            wait_for(lambda text: "过程显示设置" not in text and "FINAL_ANSWER_TOKEN" in text and "次工具调用" not in text, f"{mode}: close menu, keep answers mode")
            assert json.loads((agent / "process-fold.json").read_text()) == {"mode": "answers", "lines": 5}
            command("/reload")
            wait_for(lambda text: "Reloaded keybindings" in text, f"{mode}: reload completed")
            command("/process")
            wait_for(lambda text: "仅看回答" in text and re.search(r"折叠行数\s+5", text), f"{mode}: menu restores persisted values after reload")
            tmux("send-keys", "-t", "demo:0.0", "Enter", "Escape")
            wait_for(lambda text: "过程显示设置" not in text and "OUTPUT_A_TOKEN" in text and "OUTPUT_B_TOKEN" in text, f"{mode}: menu full mode")
            command("/process full")
            wait_for(lambda text: "OUTPUT_A_TOKEN" in text and "OUTPUT_B_TOKEN" in text and "HIDDEN_THINKING_TOKEN" in text, f"{mode}: expanded history")
            if mode == "fullscreen":
                saved = (agent / "process-fold.json").read_bytes()
                click_header()
                wait_for(lambda text: "▸ 过程 #1" in text and "OUTPUT_A_TOKEN" not in text, "fullscreen: full mode permits local collapse")
                assert (agent / "process-fold.json").read_bytes() == saved
                click_header()
                wait_for(lambda text: "▾ 过程 #1" in text and "OUTPUT_A_TOKEN" in text, "fullscreen: full mode reopens via its retained header")
            command("/process answers")
            wait_for(lambda text: "FINAL_ANSWER_TOKEN" in text and "OUTPUT_A_TOKEN" not in text and "次工具调用" not in text, f"{mode}: answers only")
            command("/process fold")
            wait_for(lambda text: "2 次工具调用" in text and "OUTPUT_A_TOKEN" not in text, f"{mode}: fold again")
            command("/process lines 3")
            wait_for(lambda _text: json.loads((agent / "process-fold.json").read_text())["lines"] == 3, f"{mode}: persist line count")
            command("/process answers")
            wait_for(lambda text: "FINAL_ANSWER_TOKEN" in text and "次工具调用" not in text, f"{mode}: persist answers mode")
            tmux("respawn-pane", "-k", "-t", "demo:0.0", launch)
            wait_for(lambda text: "FINAL_ANSWER_TOKEN" in text and "次工具调用" not in text, f"{mode}: fresh Pi process keeps answers mode")
            command("/process")
            wait_for(lambda text: "过程显示设置" in text and "仅看回答" in text and re.search(r"折叠行数\s+3", text), f"{mode}: fresh process reads preferences")
            tmux("send-keys", "-t", "demo:0.0", "Escape")
            command("/process fold")
            wait_for(lambda text: "2 次工具调用" in text and "OUTPUT_A_TOKEN" not in text, f"{mode}: reset for next test")
            print(f"process-fold PTY: {mode} menu, modes, reload and fresh-process persistence passed")

        open_tui = Path(os.environ.get("PI_OPEN_TUI_ROOT", Path.home() / ".pi/agent/npm/node_modules/pi-open-tui"))
        variants = ["isolated"]
        if open_tui.is_dir():
            variants.append("pi-open-tui")
        else:
            print("process-fold PTY: pi-open-tui combination skipped (package not installed)")
        for variant in variants:
            requests.clear()
            extension_flags = ["--no-extensions", "-e", str(ROOT / "pi/extensions/process-fold.ts")]
            if variant == "pi-open-tui":
                # Match real installation precedence: our auto-discovered extension runs
                # before package renderers, including Open TUI's compact tool view.
                (agent / "extensions").mkdir()
                (agent / "extensions/process-fold.ts").symlink_to(ROOT / "pi/extensions/process-fold.ts")
                (agent / "settings.json").write_text(json.dumps({"hideThinkingBlock": True, "quietStartup": True, "packages": [str(open_tui)]}))
                (agent / "open-tui.json").write_text(json.dumps({"thinkingPeek": {"lines": 0}, "toolView": {"mode": "compact", "extensionTools": True, "exclude": []}}))
                extension_flags = []
            (agent / "process-fold.json").write_text(json.dumps({"mode": "fold", "lines": 3}))
            launch = shlex.join(["pi", "--agent-dir", str(agent), "--no-session", "--provider", "process-test", "--model", "stub", "--no-mcp", "--no-skills", "--no-prompt-templates", "--no-context-files", "--offline", "--tui-mode", "fullscreen", *extension_flags])
            tmux("respawn-pane", "-k", "-t", "demo:0.0", launch)
            wait_for(lambda text: "stub" in text, f"live {variant}: ready")
            command("Run the local process-fold demo")
            output = wait_for(lambda text: "LIVE_FINAL_TOKEN" in text and "2 次工具调用" in text, f"live {variant}: grouped tools and final answer")
            assert "LIVE_TOOL_OUTPUT_TOKEN" not in output, output
            assert "Thinking..." not in output, output
            assert "**LIVE_THINKING_TOKEN**" not in output, output
            assert output.count("LIVE_THINKING_TOKEN") <= 1, "thinking may appear once as a collapsed activity preview, never as native blocks"
            assert len(requests) == 3, len(requests)
            click_header()
            wait_for(lambda text: "LIVE_TOOL_OUTPUT_TOKEN" in text, f"live {variant}: click streamed group")
            click_header()
            wait_for(lambda text: "LIVE_TOOL_OUTPUT_TOKEN" not in text, f"live {variant}: collapse streamed group")
            command("/process answers")
            wait_for(lambda text: "LIVE_FINAL_TOKEN" in text and "LIVE_THINKING_TOKEN" not in text and "次工具调用" not in text and "Thinking..." not in text, f"live {variant}: answers only without native placeholders")
            command("/reload")
            wait_for(lambda text: "Reloaded keybindings" in text and "LIVE_FINAL_TOKEN" in text and "Thinking..." not in text and "次工具调用" not in text, f"live {variant}: no placeholder reset after reload")
            command("/process full")
            wait_for(lambda text: "LIVE_TOOL_OUTPUT_TOKEN" in text and "LIVE_THINKING_TOKEN" in text and "**LIVE_THINKING_TOKEN**" not in text, f"live {variant}: rendered thinking and tool output")
            assert any("LIVE_TOOL_OUTPUT_TOKEN" in json.dumps(request["messages"]) for request in requests[1:]), "tool results must still reach the model"
            command("/process fold")
            wait_for(lambda text: "▸ 过程 #1" in text and "LIVE_TOOL_OUTPUT_TOKEN" not in text, f"live {variant}: reset before tool-less group")
            command("PURE_THINKING_DEMO")
            output = wait_for(lambda text: "PURE_FINAL_TOKEN" in text and "▸ 过程 #2" in text and "0 次工具调用" in text, f"live {variant}: latest tool-less thinking widget")
            assert "**PURE_THOUGHT_TOKEN**" not in output, output
            saved = (agent / "process-fold.json").read_bytes()
            click_header(2)
            wait_for(lambda text: "▾ 过程 #2" in text and "pure_code()" in text, f"live {variant}: click tool-less widget")
            click_header(2)
            wait_for(lambda text: "▸ 过程 #2" in text and "▸ 过程 #1" in text, f"live {variant}: collapse widget without changing the earlier group")
            assert (agent / "process-fold.json").read_bytes() == saved
            print(f"process-fold PTY: {variant} live SSE, two real reads, group/widget mouse, Markdown, reload and unchanged model context passed")
    finally:
        server.shutdown()
        server.server_close()
        try:
            tmux("kill-server")
        except subprocess.CalledProcessError:
            pass
