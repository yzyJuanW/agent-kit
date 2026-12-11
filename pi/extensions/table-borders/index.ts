/**
 * Experimental in-memory patch for the npm-installed pi-better-render.
 * Disable that package's direct extension entry first (extensions: []).
 * This extension delegates its full lifecycle/API to the original package;
 * only the table row loop changes, without editing any installed source.
 */
import { realpathSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import * as host from "@earendil-works/pi-coding-agent";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import * as tui from "@earendil-works/pi-tui";
import { createPatchedLoader } from "./loader.mjs";

export default async function (pi: ExtensionAPI): Promise<void> {
	// This local trial targets the installed npm CLI, which already ships jiti.
	// Do not add a second compiler dependency or assume a machine-specific path.
	const require = createRequire(realpathSync(process.argv[1]));
	const { createJiti } = require("jiti");
	const root = process.env.PI_BETTER_RENDER_ROOT ?? join(host.getAgentDir(), "npm/node_modules/pi-better-render");
	const { loadExtension } = createPatchedLoader(createJiti, root, {
		"@earendil-works/pi-coding-agent": host,
		"@earendil-works/pi-tui": tui,
	});
	const extension = await loadExtension();
	extension(pi);
}
