// @version 0.1.0
import { getSupportedThinkingLevels } from "@earendil-works/pi-ai/compat";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

export default function (pi: ExtensionAPI) {
  pi.registerShortcut("alt+-", {
    description: "降低思考强度（循环）",
    handler: async (ctx) => {
      if (!ctx.model?.reasoning) {
        ctx.ui.notify("当前模型不支持调整思考强度", "info");
        return;
      }
      // 与内置正向循环使用相同的模型档位；最低档往回切到最高档。
      const levels = getSupportedThinkingLevels(ctx.model);
      const index = levels.indexOf(pi.getThinkingLevel());
      const previous = levels[(index + levels.length - 1) % levels.length];
      pi.setThinkingLevel(previous);
      ctx.ui.notify(`Thinking: ${pi.getThinkingLevel()}`, "info");
    },
  });
}
