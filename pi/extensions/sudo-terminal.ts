// @version 0.1.0
/** Local sudo handoff. Password input goes directly to sudo, never through Pi UI/tool arguments. */
import { spawnSync } from "node:child_process";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";

export default function (pi: ExtensionAPI) {
  pi.registerTool({
    name: "sudo_terminal",
    label: "Sudo（本人认证）",
    description: "Run a local program via sudo after human approval. The terminal is handed to sudo for password input. Returns exit status only; output is visible to the human, not captured. Supply program and arguments separately, without sudo or shell syntax.",
    promptSnippet: "Run local sudo commands with secure human terminal authentication",
    promptGuidelines: ["For local commands requiring sudo, use sudo_terminal instead of asking the user to execute them manually. Never ask for a password in chat or tool arguments. sudo_terminal returns only exit status; do not invent command output or repeat a completed mutating command to obtain output."],
    executionMode: "sequential",
    parameters: Type.Object({
      program: Type.String({ minLength: 1, description: "Executable, for example apt-get or /usr/bin/id" }),
      args: Type.Array(Type.String(), { description: "Arguments passed literally (no shell expansion)" }),
    }),
    async execute(_id, { program, args }, signal, _update, ctx) {
      if (ctx.mode !== "tui" || !process.stdin.isTTY || !process.stdout.isTTY)
        throw new Error("sudo_terminal requires a local interactive terminal.");
      const command = ["sudo", "--", program, ...args].map(x => JSON.stringify(x)).join(" ");
      if (!await ctx.ui.confirm("允许管理员操作？", `${command}\n\n密码直接输入给 sudo，不进入聊天。输出只在终端显示。` , { signal }))
        throw new Error("User cancelled sudo approval. Do not retry without user permission.");
      if (signal?.aborted) throw new Error("Cancelled before execution");
      // Follow Pi's interactive-shell example: release raw-mode input before sudo reads the terminal.
      const status = await ctx.ui.custom<number | null>((tui, _theme, _kb, done) => {
        tui.stop();
        let result;
        try {
          process.stdout.write("\x1b[2J\x1b[H");
          console.log("管理员操作：", command, "\n密码输入不回显；Ctrl+C 可中断。\n");
          result = spawnSync("sudo", ["--", program, ...args], { cwd: ctx.cwd, stdio: "inherit" });
          if (result.error) throw result.error;
        } finally {
          tui.start();
          tui.requestRender(true);
        }
        done(result.status);
        return { render: () => [], invalidate: () => {} };
      });
      return {
        content: [{ type: "text", text: `sudo exited with status ${status ?? "signal/unknown"}. Output was shown in the human terminal and was NOT captured. Do not assume output contents.` }],
        details: { exitCode: status },
        isError: status !== 0,
      };
    },
  });
}
