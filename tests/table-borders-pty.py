"""Exercise the real npm Pi CLI in a private tmux server; no model requests.
Requires globally installed Pi and pi-better-render (or PI_*_ROOT overrides).
"""
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
PI = Path(os.environ.get("PI_PACKAGE_ROOT") or subprocess.check_output(["npm", "root", "-g"], text=True).strip())
if not os.environ.get("PI_PACKAGE_ROOT"):
    PI /= "@earendil-works/pi-coding-agent"
RENDERER = Path(os.environ.get("PI_BETTER_RENDER_ROOT", Path.home() / ".pi/agent/npm/node_modules/pi-better-render"))

with tempfile.TemporaryDirectory(prefix="table-borders-pty-") as directory:
    work = Path(directory)
    agent = work / "agent"
    agent.mkdir()
    # Match the local trial: retain the package, filter out its direct entry,
    # and auto-discover our delegating extension instead of loading it twice.
    settings = {"quietStartup": True, "packages": [{"source": str(RENDERER), "extensions": []}]}
    (agent / "settings.json").write_text(json.dumps(settings))
    (agent / "extensions").mkdir()
    patch_link = agent / "extensions/table-borders"
    patch_link.symlink_to(ROOT / "pi/extensions/table-borders", target_is_directory=True)
    fixture = r"""
const { SessionManager } = await import(process.env.PI_TEST_ROOT + '/dist/core/session-manager.js');
const sm = SessionManager.create(process.env.PI_TEST_WORK, process.env.PI_TEST_WORK + '/sessions');
const usage = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, totalTokens: 0, cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 } };
sm.appendMessage({ role: 'user', content: 'isolated table display check', timestamp: Date.now() });
sm.appendMessage({ role: 'assistant', content: [{ type: 'text', text: '| 方案 | 能做到什么 | 对你的适用性 |\n| --- | --- | --- |\n| 仅 VS Code 配置 | 显示进程、命令等信息 | 不够：等待输入时进程仍然运行 |\n| Pi 插件更新标题 / 进度 | 显示工作中、等输入等状态 | 最轻，但标题在窄栏里不可见 |\n| Pi 插件 + VS Code 插件 | 准确状态、集中列表、点击切换终端 | 最完整，但原生终端图标仍受 API 限制 |\n\nTABLE_END_TOKEN\n\n**标题：**正文' }], api: 'anthropic-messages', provider: 'anthropic', model: 'claude-sonnet-4-5', usage, stopReason: 'stop', timestamp: Date.now() });
console.log(sm.getSessionFile());
"""
    env = {**os.environ, "PI_TEST_ROOT": str(PI), "PI_TEST_WORK": str(work)}
    session = subprocess.check_output(["node", "--input-type=module", "-e", fixture], env=env, text=True).strip()
    original_session = Path(session).read_bytes()
    socket = str(work / "tmux.sock")

    def tmux(*args):
        return subprocess.check_output(["tmux", "-S", socket, *args], text=True, stderr=subprocess.STDOUT)

    def screen():
        return tmux("capture-pane", "-p", "-t", "demo:0.0")

    def wait_for(predicate, label):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            output = screen()
            if predicate(output):
                assert "Failed to load extension" not in output, output
                return output
            time.sleep(0.1)
        raise AssertionError(f"{label}\n{output}")

    def command(text):
        tmux("send-keys", "-t", "demo:0.0", "-l", text)
        tmux("send-keys", "-t", "demo:0.0", "Enter")

    def table_ready(output):
        return "TABLE_END_TOKEN" in output and sum("├" in line and "┼" in line for line in output.splitlines()) == 3

    try:
        for mode in ["fullscreen", "regular"]:
            launch = shlex.join(["env", "PI_BETTER_RENDER_ROOT=" + str(RENDERER), "pi", "--agent-dir", str(agent), "--session", session, "--no-mcp", "--no-skills", "--no-prompt-templates", "--no-context-files", "--offline", "--tui-mode", mode, "-e", str(ROOT / "pi/extensions/cjk-bold-compat/index.ts")])
            if mode == "fullscreen":
                tmux("-f", "/dev/null", "new-session", "-d", "-s", "demo", "-x", "100", "-y", "60", "-c", str(work), launch)
            else:
                tmux("resize-window", "-t", "demo", "-x", "100", "-y", "60")
                tmux("respawn-pane", "-k", "-t", "demo:0.0", launch)
            wait_for(table_ready, f"{mode}: initial table")
            tmux("resize-window", "-t", "demo", "-x", "46", "-y", "60")
            output = wait_for(lambda output: table_ready(output) and any("╭" in line and len(line.strip()) <= 44 for line in output.splitlines()), f"{mode}: narrow table")
            assert "**标题：**正文" not in output, output
            command("/reload")
            wait_for(lambda output: table_ready(output) and "Reloaded keybindings" in output, f"{mode}: reload")
            tmux("resize-window", "-t", "demo", "-x", "100", "-y", "60")
            wait_for(lambda output: table_ready(output) and any("╭" in line and len(line.strip()) > 46 for line in output.splitlines()), f"{mode}: widen again")
            print(f"PASS: {mode}, actual CLI loading, restored table, narrow/wide resize, reload, CJK-bold coexistence")
        patch_link.unlink()
        settings["packages"] = [str(RENDERER)]
        (agent / "settings.json").write_text(json.dumps(settings))
        command("/reload")
        wait_for(lambda output: "TABLE_END_TOKEN" in output and sum("├" in line and "┼" in line for line in output.splitlines()) == 1, "removal restores the original renderer")
        print("PASS: remove patch, restore direct package entry, reload returns to original table")
        # Pi may append unrelated session metadata; the original message entries
        # must remain an unchanged prefix, rather than being rewritten for display.
        assert Path(session).read_bytes().startswith(original_session)
    finally:
        subprocess.run(["tmux", "-S", socket, "kill-server"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
