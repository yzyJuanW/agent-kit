// @version 0.2.0
import { basename } from "node:path";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

// Local silent desktop notifications; summaries may appear on the lock screen.
// Requires Pi's agent_settled event; agent_end can precede retries and queued work.
const MIN_DURATION_MS = 10_000;
const APPLESCRIPT = `on run argv
  display notification (item 2 of argv) with title (item 1 of argv)
end run`;

export default function (pi: ExtensionAPI) {
  let startedAt: number | undefined;
  let request = "";
  let reply = "";

  // Keep notifications readable without another model call or exposing Markdown links.
  function plainSummary(text: string) {
    const plain = text.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      .replace(/^[>#\s]+/gm, "").replace(/[*_`]/g, "").replace(/\s+/g, " ").trim();
    const chars = Array.from(plain);
    return chars.length > 160 ? chars.slice(0, 159).join("") + "…" : plain;
  }

  pi.on("message_end", (event, ctx) => {
    if (ctx.mode !== "tui") return;
    const message = event.message;
    if (message.role !== "user" && message.role !== "assistant") return;
    const text = typeof message.content === "string" ? message.content
      : message.content.filter(part => part.type === "text").map(part => part.text).join("\n");
    if (message.role === "user") {
      request = text;
      reply = "";
    } else reply = text;
  });

  async function notify(ctx: ExtensionContext, body: string) {
    const title = `Pi · ${basename(ctx.cwd) || ctx.cwd}`;
    let command: string;
    let args: string[];
    if (process.platform === "darwin") {
      command = "osascript";
      // Pass project names as data, never interpolate them into AppleScript.
      args = ["-e", APPLESCRIPT, "--", title, body];
    } else if (process.platform === "linux") {
      command = "notify-send";
      // notify-send accepts byte (not boolean) for the suppress-sound hint.
      args = ["--app-name=Pi", "--hint=byte:suppress-sound:1", "--", title, body];
    } else {
      ctx.ui.notify("Desktop notifications support macOS and Linux only.", "warning");
      return;
    }

    try {
      const result = await pi.exec(command, args, { timeout: 5000 });
      if (result.code !== 0 || result.killed) {
        throw new Error(`${command} exited ${result.code}: ${result.stderr.trim()}`);
      }
    } catch (error) {
      // Missing binaries and desktop-session failures must remain visible in Pi.
      ctx.ui.notify(`Desktop notification failed: ${error instanceof Error ? error.message : String(error)}`, "warning");
    }
  }

  pi.on("agent_start", (_event, ctx) => {
    // Keep the first start across automatic retries/compaction/queued follow-ups.
    if (ctx.mode === "tui") startedAt ??= Date.now();
  });

  pi.on("agent_settled", async (event, ctx) => {
    const start = startedAt;
    // Only the last assistant reply counts; never reuse a previous task's recap.
    const recap = reply.match(/^\s*>\s*RECAP:\s*(.*(?:\n[ \t]*>[^\n]*)*)/m)?.[1];
    const body = plainSummary(recap ?? "") || (request ? `本轮已结束：${plainSummary(request)}` : "本轮已结束，请查看结果。");
    startedAt = undefined;
    request = reply = "";
    if (ctx.mode !== "tui" || start === undefined || event.aborted) return;
    if (Date.now() - start <= MIN_DURATION_MS) return;
    // Settled means waiting for input, not that the requested task succeeded.
    await notify(ctx, plainSummary(body));
  });

  pi.on("session_shutdown", () => { startedAt = undefined; request = reply = ""; });

  pi.registerCommand("notify-test", {
    description: "Send a silent desktop test notification (no model call)",
    handler: async (_args, ctx) => {
      if (ctx.mode === "tui") await notify(ctx, "桌面通知测试：看到这条消息说明通知已送达。");
    },
  });
}
