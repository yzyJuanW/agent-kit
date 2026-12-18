// @version 0.3.0
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

export default function (pi: ExtensionAPI) {
  let timer: ReturnType<typeof setInterval> | undefined;
  let generation = 0;
  let busy: number | undefined;
  // Temporary UI preference: reload/session replacement restores the default.
  let hidden = false;
  async function refresh(ctx: ExtensionContext, force = false) {
    if (hidden || ctx.model?.provider !== "openai-codex") {
      generation++;
      ctx.ui.setStatus("codex-usage", undefined);
      return;
    }
    if (busy !== undefined && !force) return;
    const current = ++generation;
    busy = current;
    try {
      const token = await ctx.modelRegistry.getApiKeyForProvider("openai-codex");
      if (!token) throw new Error("Not logged in");
      const payload = JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString());
      const account = payload["https://api.openai.com/auth"]?.chatgpt_account_id;
      const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
      if (account) headers["ChatGPT-Account-Id"] = account;
      const response = await fetch("https://chatgpt.com/backend-api/wham/usage", { headers, signal: AbortSignal.timeout(10000) });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json() as any;
      const windows = [data.rate_limit?.primary_window, data.rate_limit?.secondary_window];
      const format = (seconds: number, label: string) => {
        const w = windows.find(x => x?.limit_window_seconds === seconds);
        if (!w || typeof w.used_percent !== "number") return `${label} --`;
        const reset = typeof w.reset_at === "number" ? new Date(w.reset_at * 1000).toLocaleString("en-GB", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "unknown";
        return `${label} ${Math.max(0, Math.min(100, 100 - w.used_percent))}% (${reset} reset)`;
      };
      if (current === generation) ctx.ui.setStatus("codex-usage", `${format(18000, "5h")} · ${format(604800, "weekly")}`);
    } catch {
      if (current === generation) ctx.ui.setStatus("codex-usage", "Codex usage unavailable");
    } finally {
      // A superseded request must not release the newer request's busy guard.
      if (busy === current) busy = undefined;
    }
  }
  pi.registerCommand("codex-usage-hide", {
    description: "Temporarily hide Codex usage and pause automatic queries",
    handler: async (_args, ctx) => {
      hidden = true;
      generation++; // Ignore results from requests started before hiding.
      ctx.ui.setStatus("codex-usage", undefined);
      ctx.ui.notify("Codex usage hidden. Use /codex-usage-refresh to show it again.", "info");
    },
  });
  pi.registerCommand("codex-usage-refresh", {
    description: "Refresh Codex usage now and restore its display",
    handler: async (_args, ctx) => {
      if (ctx.model?.provider !== "openai-codex") {
        ctx.ui.notify("Select an openai-codex model to display Codex usage.", "warning");
        return;
      }
      hidden = false;
      ctx.ui.setStatus("codex-usage", "Refreshing Codex usage…");
      // Manual refresh supersedes an in-flight automatic request.
      await refresh(ctx, true);
    },
  });
  pi.on("session_start", async (_event, ctx) => {
    void refresh(ctx);
    if (timer) clearInterval(timer);
    timer = setInterval(() => void refresh(ctx), 5 * 60 * 1000);
  });
  pi.on("model_select", async (_event, ctx) => { void refresh(ctx); });
  pi.on("agent_settled", (event, ctx) => {
    // A query started before the reply may not include its usage.
    if (!event.aborted) void refresh(ctx, true);
  });
  pi.on("session_shutdown", () => { generation++; if (timer) clearInterval(timer); });
}
