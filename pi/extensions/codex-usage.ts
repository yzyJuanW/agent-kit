import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

export default function (pi: ExtensionAPI) {
  let timer: ReturnType<typeof setInterval> | undefined;
  let generation = 0;
  let busy = false;
  async function refresh(ctx: ExtensionContext) {
    if (ctx.model?.provider !== "openai-codex") {
      generation++;
      ctx.ui.setStatus("codex-usage", undefined);
      return;
    }
    if (busy) return;
    busy = true;
    const current = ++generation;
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
    } finally { busy = false; }
  }
  pi.on("session_start", async (_event, ctx) => {
    void refresh(ctx);
    if (timer) clearInterval(timer);
    timer = setInterval(() => void refresh(ctx), 5 * 60 * 1000);
  });
  pi.on("model_select", async (_event, ctx) => { void refresh(ctx); });
  pi.on("session_shutdown", () => { generation++; if (timer) clearInterval(timer); });
}
