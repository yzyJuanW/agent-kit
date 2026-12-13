// @version 0.1.1
import type { ExtensionAPI, InputEvent } from "@earendil-works/pi-coding-agent";

const RETRY = "重新检测";
const SEND = "本次跳过检查并发送";
const CANCEL = "取消发送，保留输入";

/**
 * Gate interactive prompts before Pi records/queues them. This is connectivity
 * checking, not a provider health/auth check: any HTTP response is sufficient.
 * Uses Pi's global fetch (and its global HTTP proxy dispatcher), not curl or ping.
 * Auth-specific endpoints, provider-scoped proxy overrides and custom transports
 * can differ from this probe; the user can bypass a failed probe for this input.
 */
export default function (pi: ExtensionAPI) {
  // setEditorText cannot restore inline image data. Keep cancelled attachments
  // in memory for the next interactive submission, even if its text is edited.
  let retainedImages: InputEvent["images"];
  pi.on("session_shutdown", () => { retainedImages = undefined; });

  pi.on("input", async (event, ctx) => {
    if (ctx.mode !== "tui" || event.source !== "interactive" || !ctx.model) {
      return { action: "continue" };
    }
    const images = [...(retainedImages ?? []), ...(event.images ?? [])];
    retainedImages = undefined;

    while (true) {
      let failure: string | undefined;
      ctx.ui.setStatus("network-check", "正在检查连接…");
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 5000);
      try {
        const url = new URL(ctx.model.baseUrl);
        if (!["https:", "http:"].includes(url.protocol)) {
          throw new Error("UNSUPPORTED_PROTOCOL");
        }
        // No credentials, prompt, or generation request; don't follow redirects
        // to unrelated login pages. HEAD responses have no body to download.
        url.username = "";
        url.password = "";
        url.search = "";
        url.hash = "";
        await fetch(url, { method: "HEAD", redirect: "manual", signal: controller.signal });
      } catch (error) {
        // Show only error codes, never raw messages/URLs that may contain secrets.
        const cause = error instanceof Error ? error.cause : undefined;
        const code = cause && typeof cause === "object" && "code" in cause ? String(cause.code) : undefined;
        failure = controller.signal.aborted
          ? "连接检测超时（5 秒），不一定是断网。本次尚未发送。"
          : `连接检测未通过${code && /^[A-Z0-9_]+$/.test(code) ? `（${code}）` : ""}，请检查网络或代理。本次尚未发送。`;
      } finally {
        clearTimeout(timer);
        ctx.ui.setStatus("network-check", undefined);
      }

      if (failure) {
        const choice = await ctx.ui.select(failure, [RETRY, SEND, CANCEL]);
        if (choice === RETRY) continue;
        if (choice !== SEND) {
          retainedImages = images.length ? images : undefined;
          // Don't discard a new draft typed while the probe was in progress.
          const draft = ctx.ui.getEditorText();
          ctx.ui.setEditorText(draft && draft !== event.text ? `${event.text}\n${draft}` : event.text);
          ctx.ui.notify(`本次未发送，输入已保留。${images.length ? "图片暂存在内存，将随下次输入发送；重载或切换会话会清除。" : ""}`, "warning");
          return { action: "handled" };
        }
      }
      // Continue the original pipeline, including skill/template expansion and
      // steering mode. Do not re-inject a message (which could run hooks twice).
      return images.length
        ? { action: "transform", text: event.text, images }
        : { action: "continue" };
    }
  });
}
