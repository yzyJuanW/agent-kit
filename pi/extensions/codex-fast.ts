// @version 0.1.0
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

/**
 * Session-local Codex Fast switch. No credentials, model or reasoning changes.
 * /reload and session replacement reset it to off to avoid unexpected quota use.
 * "Requested" deliberately does not claim that the server granted priority.
 */
export default function codexFast(pi: ExtensionAPI) {
  let enabled = false;

  function updateStatus(ctx: ExtensionContext) {
    if (!ctx.hasUI) return;
    const status = !enabled ? "off" : ctx.model?.provider === "openai-codex" ? "requested" : "standby (Codex only)";
    ctx.ui.setStatus("codex-fast", `Fast: ${status}`);
  }

  pi.on("session_start", (_event, ctx) => {
    enabled = false;
    updateStatus(ctx);
  });
  pi.on("model_select", (_event, ctx) => updateStatus(ctx));

  pi.registerCommand("fast", {
    description: "Codex Fast: /fast on|off|status (may consume more subscription quota)",
    handler: async (args, ctx) => {
      const action = args.trim().toLowerCase() || "status";
      if (!["on", "off", "status"].includes(action)) {
        if (ctx.hasUI) ctx.ui.notify("用法：/fast on|off|status", "warning");
        return;
      }
      if (action !== "status") enabled = action === "on";
      updateStatus(ctx);
      if (ctx.hasUI) {
        ctx.ui.notify(
          enabled
            ? "Fast 请求已开启：仅对 Codex 发送 priority；不改变模型或思考强度。可能更快消耗订阅额度，实际加速由服务端决定。新会话或 /reload 后关闭。"
            : "Fast 请求已关闭：不注入 service_tier，沿用原请求设置。",
          "info",
        );
      }
    },
  });

  pi.on("before_provider_request", (event, ctx) => {
    if (!enabled || ctx.model?.provider !== "openai-codex" || ctx.model.api !== "openai-codex-responses") return;
    const payload = event.payload as Record<string, unknown> | null;
    // Skip non-model/background payloads; preserve every field we do not own.
    if (!payload || typeof payload !== "object" || payload.model !== ctx.model.id) return;
    return { ...payload, service_tier: "priority" };
  });
}
