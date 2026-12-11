import { readFileSync } from "node:fs";
import { join } from "node:path";

// Keep the patch tied to an exact upstream statement. An upstream change must
// fail visibly rather than silently applying a different or partial patch.
const original = 'for (const row of rows) lines.push(...renderRow(row, false));';
const replacement = `for (const [index, row] of rows.entries()) {
		if (index > 0) lines.push(rule("├", "┼", "┤"));
		lines.push(...renderRow(row, false));
	}`;

export function patchTableSource(source) {
	if (source.split(original).length !== 2) {
		throw new Error("table-borders: pi-better-render 的表格代码已变化，补丁未应用。请停用补丁并恢复原插件入口。");
	}
	return source.replace(original, replacement);
}

/**
 * Load the installed renderer unchanged except for its table row loop.
 * The compiler and module caches are disabled: neither upstream source nor
 * its cached compiled output is written. All imports share this loader's
 * module graph, so commands, settings, caches and rendering keep one state.
 * virtualModules must contain Pi's live host exports, not duplicate classes.
 */
export function createPatchedLoader(createJiti, root, virtualModules) {
	const tablePath = join(root, "src/core/render/table.ts");
	const patchedTable = patchTableSource(readFileSync(tablePath, "utf8"));
	const options = { moduleCache: false, fsCache: false, tryNative: false, virtualModules };
	const compiler = createJiti(import.meta.url, options);
	let applied = false;
	const loader = createJiti(import.meta.url, {
		...options,
		transform(input) {
			if (input.filename === tablePath) {
				input = { ...input, source: patchedTable };
				applied = true;
			}
			return { code: compiler.transform(input) };
		},
	});
	return {
		loader,
		async loadExtension() {
			const extension = await loader.import(join(root, "src/pi/index.ts"), { default: true });
			if (!applied) throw new Error("table-borders: 未拦截到表格模块，补丁未应用。");
			return extension;
		},
	};
}
