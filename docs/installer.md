# Interactive Installer

English | [中文](installer.zh-CN.md) · [Back to guide](guide.md)

Supports macOS/Linux and Node.js 20+, with no npm dependencies. Only current-user global resources are managed. Pi, Codex, tmux, and Node.js themselves are not installed. Skills, extensions, themes, and AGENTS.md are copied by default and do not depend on the repository location afterward. After selecting components, choose copy or symlink; use `--link` on the command line for symlinks, which require a stable repository location. Reinstall to update copies. Configuration merging, the Codex snippet, and third-party packages are unaffected. Switching modes requires menu approval or `--replace` for conflicts and creates backups first.

Run from the repository root:

```bash
node install.mjs             # Main menu
node install.mjs install     # Open installation selection directly
node install.mjs list
```

With no arguments, open the main menu: install components, check environment, backups and restore, or exit. Pages redraw the current screen. The installation tree groups shared skills, Pi (extensions, themes, preferences, third-party packages, AGENTS.md), and Codex; nothing is selected by default. Prompts and diagnostics support Chinese and English.

- `↑/↓` moves or scrolls, `Enter` continues, `Esc` returns to the previous page, and `Ctrl+C` exits the menu.
- In the tree, Space toggles selection and `←/→` collapses or expands. A partially selected or unchecked parent selects every descendant; a fully selected parent clears them, including hidden nodes. `[-]` means partially selected.
- Returning preserves installation selections, collapsed groups, and cursor position. After reviewing the plan, enter the confirmation page and type `yes`, then Enter, to execute; `Esc` returns to the plan.
- Menu navigation is inactive during execution. After a successful installation, Enter exits and leaves execution logs in the terminal. After a failed installation or restore execution, Enter returns to the menu (save logs before returning). Failures display errors and available recovery instructions without automatic rollback.
- Backups and restore shows existing batches and recovery plans, not independent full backups; backups are still created automatically before mutations.

Menus require both input and output to be terminals; no arguments outside a terminal displays help. Commands with explicit component IDs keep their existing behavior. Menus always require typed `yes`, even with `--yes`; specify component IDs for automation. When interactive installation finds file conflicts, continue to choose “Back up and replace conflicts, then install.” The default returns to the plan without overwriting; replacement still requires typing `yes`. Approval applies only to the current plan and never bypasses dependency or path-safety errors. Recovery conflicts still require `--replace`. Alternatively, use `node install.mjs menu --replace` to permit replacements in advance, or `node install.mjs install --dry-run` to browse plans without execution.

## Skill and extension versions

Local skills / Pi extensions compare versions carried by the resources: upgrades allow replacement; unversioned targets get a note and allow replacement; downgrades warn and require typing `yes` in a terminal. Neither `--yes` nor `--replace` bypasses downgrade approval; noninteractive downgrades are blocked. Same-version identical contents are skipped; differences or copy/symlink switches retain existing conflict approval. This waives only extra conflict authorization, not ordinary final confirmation, backups, or safety checks. Legacy location migration requires separate approval. Restore does not block reverting versions.

`list` displays component versions. Markers travel with copies, backups, and restores. Symlinks track the repository immediately and cannot pin versions or protect against downgrades caused by repository switches. See [version management](versions.md) for sources, full rules, Git history evidence, and VS Code / third-party package scope.

## Language

The same `install.mjs` supports Chinese and English menus, prompts, help, and installer errors, without another entry point or dependency:

```bash
node install.mjs install --lang zh
node install.mjs install --lang en
node install.mjs --lang=en doctor
```

Place `--lang zh|en` or `--lang=zh|en` before or after the command. Without an explicit choice, the first nonempty value of `LC_ALL`, `LC_MESSAGES`, then `LANG` determines the language: Chinese locales use Chinese; all others, including unset locales, use English. Language selection does not modify system locales or write configuration. Third-party output and raw system errors are unchanged. Commands, component IDs, and the confirmation word `yes` are not translated. Backups can be restored in either interface language.

## Commands

```bash
# Read-only checks: no network, third-party commands, or backups
node install.mjs doctor
node install.mjs doctor tmux pi-ui
node install.mjs install tmux tmux-pick eva-themes --dry-run

# Named components, with interactive confirmation
node install.mjs install tmux tmux-pick eva-themes

# Automation: explicit components, no final prompt
node install.mjs install pi-ui pi-memory --yes

# Explicitly allow replacement after inspecting conflicts; backups still apply
node install.mjs install agents-pi --replace

node install.mjs backups
node install.mjs restore <batch-id> --dry-run
node install.mjs restore <batch-id>
```

On the command line, `--yes` does not permit conflicting replacements; `--replace` does. Interactive installation also allows explicit approval on the conflict selection page. Any blocking error prevents the entire installation. With no component IDs, `doctor` checks everything; missing dependencies for any component produce a nonzero exit code, not a claim that other installed components are broken. `--dry-run` displays conflicts without executing; blocking errors still return nonzero. No changes means no backup batch.

## Components and scope

| ID | Action |
|---|---|
| `tmux` | Copy the complete directory (or symlink) to `~/.agents/skills/tmux`; treat duplicates at `~/.pi/agent/skills/tmux` and `~/.codex/skills/tmux` as migration conflicts. With approval, install the canonical location first, then back up and remove old locations. Use the repository version without merging local edits; recovery restores old locations |
| `source-compass` | Copy or link to `~/.agents/skills/source-compass`. Interactive diagrams require a separate `archify` skill installation. |
| `tmux-pick`, `skill-mentions`, `codex-usage`, `codex-fast`, `thinking-down`, `desktop-notify`, `pi-ade` (Pi side only) | Copy (or symlink) into `~/.pi/agent/extensions/` |
| `table-borders` (experimental) | Copy the complete patch directory (or symlink it) to `~/.pi/agent/extensions/table-borders`; back up and set the installed pi-better-render package's `extensions` to `[]` so the patch loads it instead. Preserve version pins and other fields; do not edit upstream source |
| `eva-themes` | Copy (or symlink) all three themes into `~/.pi/agent/themes/`, without activation |
| `eva-light` | Merge the `theme` setting; requires an existing theme or selecting `eva-themes` too |
| `pi-ui` | Merge `hideThinkingBlock` and `showHardwareCursor` |
| `pi-model` | Merge `defaultProvider` and `defaultModel`; account/model availability is not verified |
| `agents-pi`, `agents-codex` | Copy (or symlink) to the respective user AGENTS.md, affecting all projects; no semantic merge |
| `codex-snippet` | Copy to `~/.codex/agent-kit-preferences.toml` for manual merging; leave `config.toml` untouched |
| Third-party package names, e.g. `pi-memory`, `@ff-labs/pi-fff` | Run `pi install npm:<package-name>` |

`pi/settings.json` is the single source for Pi preferences and third-party package declarations. Use `list` for actual components; add local resources through the small catalog in `install.mjs`. External installation currently supports only the npm Pi packages declared here, not arbitrary remote scripts or a general plugin marketplace.

Third-party commands run directly without a shell, from HOME, with terminal input/output inherited. There is no automatic privilege escalation, retry, missing-dependency installation, or unrelated package update. Existing npm declarations with the same package name, including pinned versions and resource filters, are preserved and skipped. This means “configured,” not verified cache contents or runtime loading. New installs check exit status and the package declaration; restart Pi to verify loading. Use Pi's own package management if an existing declaration has a missing cache.

`table-borders` requires pi-better-render to be declared and its renderer entry and table source to exist in the default npm cache. Missing prerequisites block the entire installation, without implicit network access. Run `node install.mjs install pi-better-render` separately first; repair a declared package with missing cache through Pi package management before installing the patch. The patch explicitly replaces that package's `extensions` filter with `[]` to prevent duplicate loading, preserving version pins and other resource filters. Restoring its batch restores both the patch directory and original settings. Only the tested npm Pi CLI loading method is supported; see the [patch README (Chinese)](../pi/extensions/table-borders/README.md) for runtime compatibility.

Only selected configuration keys are merged; apart from the patch entry switch above, unrelated keys and packages remain. JSON is reformatted. Old values are not printed to avoid exposing secrets. Invalid JSON, symlinked settings, directory conflicts, or symlinked parent directories below HOME block installation instead of writing through links. Pi components are rejected when `PI_CODING_AGENT_DIR` is set; only the default user directory is supported initially. Detection is not a third-party code security audit and does not scan all custom resource paths.

## Backup and recovery

Before actual changes, the installer creates:

```text
~/.local/state/agent-kit/backups/<batch-id>/manifest.json
```

The manifest contains both the operation journal and recovery data: original file bytes in base64 with POSIX permissions, symlink targets, or original absence. Skill and table-borders directories recursively record content and directory permissions and are backed up, replaced, and restored as a whole; recovery checks the entire directory for later edits. Only managed targets are read, not entire user directories. Directories use `0700`, manifests `0600`. **Base64 is not encryption**; backups can contain credentials and must not be committed or shared.

Each step records its original state before mutation and its result afterward. Backup failure prevents that step. Installation failure stops subsequent steps and prints a recovery command; there is no automatic rollback. Empty directories are retained. ACLs, extended attributes, timestamps, and hard-link relationships are not preserved; this is not a power-loss-safe transaction system.

Recovery restores whole files, without reverse merging:

- Current content matches the recorded installation result: restore normally.
- Originally absent: remove the file, skill directory, or symlink created by installation.
- Already restored: skip.
- Modified afterward, or interrupted before completion was recorded: block by default. Inspect manually before using `restore <batch-id> --replace`.
- Recovery creates another backup first, so even the state before a forced restore can be recovered.

Third-party commands only receive coverage for the known Pi settings file. Package caches, dependencies, and arbitrary installation-script changes are not uninstalled or undone. Restoring configuration is not a complete third-party rollback. Third-party code runs with user privileges and can even damage backups; backups are not a sandbox. Old backups are not deleted automatically; remove batch directories manually once no longer needed.

An exclusive lock prevents simultaneous installers/restores, but cannot prevent Pi or an editor from changing configuration. Close programs that write configuration during execution. Abnormal termination can leave `backups/.lock`; remove it only after confirming no installer is running, then inspect the backup and recover.

## Verification

```bash
node --check install.mjs
node --check installer-ui.mjs
node tests/install.mjs
python3 tests/install-ui-pty.py
```

Tests use temporary HOME directories and stub Pi/tmux commands, without touching real global configuration or the network. Coverage includes read-only previews, idempotence, conflicts, merge preservation, permissions, link recovery, protection of subsequent edits, failed external commands, interrupted journal entries, and table-borders prerequisites, whole-directory copy/symlink installation, package entry switching and batch recovery. Language options, locale precedence, bilingual output, and cross-language recovery are also covered, along with directory/single-file/split-component upgrades, unversioned adoption, numeric version comparison, noninteractive downgrade blocking, malformed versions, same-version conflicts, and version restoration. Pseudo-terminal tests require Python 3 and cover back navigation, retained selection, selecting collapsed descendants, confirmation cancellation, actual installation/recovery, and typed-yes downgrade approval/cancellation through both CLI and menus, in an isolated HOME without network access. Real third-party installation and visual behavior across terminal emulators still require manual verification.
