# My Agent Kit

English | [中文](README.zh-CN.md)

My personal agent kit: shared instructions, sanitized settings, skills, Pi extensions, and themes for use across projects with tools such as Pi and Codex. These are tuned to my workflow; adjust environment-specific settings before reusing them.

See the [installation and usage guide](docs/guide.md) for setup, synchronization, and detailed workflows. Run `node install.mjs` for the [interactive installer](docs/installer.md) main menu: install through a selection tree, check the environment, or browse backups and restore, with conflict checks and backups before installation (macOS/Linux, Node.js 20+). Interactive installation offers backup and replacement for file conflicts, with no overwrite by default. Local skills, extensions, themes, and AGENTS.md are copied by default; choose symlinks in the menu or with `--link`. The same entry point supports Chinese and English via `--lang zh` or `--lang en`, defaulting to the system locale. User-level resources change only when you explicitly install; entire agent home directories or upstream plugin repositories are not copied.

Local skills and Pi extensions have independent versions, shown by `node install.mjs list`. Upgrades allow replacement; unversioned targets get a note; downgrades warn and require typing `yes` in a terminal (`--yes` cannot bypass this). All mutations are still backed up, and same-version content differences remain conflicts. See [version management](docs/versions.md) for the Git-derived baseline and maintenance rules.

## Configuration

- [AGENTS.md](AGENTS.md): shared behavior rules for use across projects, not development instructions for this repository.
- [pi/settings.json](pi/settings.json): personal Pi preferences and third-party package declarations; Pi installs and manages third-party plugins.
- [pi/keybindings.json](pi/keybindings.json): Pi shortcuts for manual merging into user configuration; `Alt+=` raises thinking effort, paired with the extension below for `Alt+-` to lower it, replacing the original `Shift+Tab` binding.
- [codex/config.toml.example](codex/config.toml.example): manually selected Codex preferences, not a complete configuration backup.

Authentication data, secrets, sessions, caches, databases, terminal captures, device identifiers, and machine-specific project settings stay outside this repository. Always review changes before committing.

## Skills

Skills live in [skills/](skills), with usage described in each skill's `SKILL.md`.

- [tmux](skills/tmux): operate interactive terminals through local tmux panes, including SSH connections established by the user. Adapted from mitsuhiko/agent-stuff; see [provenance and licensing](skills/tmux/UPSTREAM.md) (in Chinese).
- [source-compass](skills/source-compass/README.md): read code step by step, switch views, and resume across sessions. **Generating or updating interactive HTML diagrams requires the separately installed `archify` skill.** Text walkthroughs and plain-text diagrams work without it.

## Pi Extensions

- [Pi ADE](https://github.com/yzyJuanW/vscode-kit/blob/main/extensions/pi-ade/README.en.md): track local Pi TUI sessions in this VS Code window’s integrated terminals. Install the reporter with `node install.mjs install pi-ade` and the VSIX separately. See the extension guide for setup, limits and removal.

Extensions live in [pi/extensions/](pi/extensions).

- [tmux-pick.ts](pi/extensions/tmux-pick.ts): `/tmux-pick` selects multiple panes locally and attaches targets to the next message, without model calls during selection.
- [skill-mentions.ts](pi/extensions/skill-mentions.ts): complete `$skill` mentions in the editor; single mentions use Pi's native skill expansion, while multiple skills load in mention order with duplicates removed.
- [codex-usage.ts](pi/extensions/codex-usage.ts): show remaining 5-hour and weekly allowances and reset times in the status bar when using `openai-codex`. Usage refreshes after each completed response, except on cancellation. `/codex-usage-hide` temporarily hides it and pauses automatic queries; `/codex-usage-refresh` refreshes immediately and restores the display. Hidden state is not persisted; reloading or switching sessions restores the default display.

- [desktop-notify.ts](pi/extensions/desktop-notify.ts): silent local macOS/Linux desktop notifications after interactive runs longer than 10 seconds fully settle; cancelled runs stay silent. The body uses the last reply's `RECAP`, falling back to the current request, capped at 160 characters; this content may appear on the lock screen. Use `/notify-test` to test delivery; see [setup and requirements](docs/guide.md#desktop-completion-notifications).

- [sudo-terminal.ts](pi/extensions/sudo-terminal.ts): provides `sudo_terminal` to run local sudo commands in an interactive terminal after human approval. Passwords go directly to sudo, never through chat. Output is visible only in the terminal; the model receives exit status only. Remote SSH sudo is not supported.

- [network-check.ts](pi/extensions/network-check.ts): check the current model endpoint before each interactive submission. On a connection error or 2-second timeout, retry, bypass once, or cancel and restore input; never automatically resend. Covers all providers without checking authentication or service health; see [setup and limitations](docs/guide.md#pre-send-network-check).

- [cjk-bold-compat](pi/extensions/cjk-bold-compat): repair CJK bold display for `**标题：**正文` in pi-better-render, transforming only the assistant display copy without changing original messages or model context. Run `node install.mjs install cjk-bold-compat`, then `/reload`. Requires Pi's `registerMarkdownTransformer` API; see the extension README (Chinese) for scope and limitations.
- [circled-numbers](pi/extensions/circled-numbers.ts): display standalone ⓪–⑳ as `(0)`–`(20)` in assistant replies to avoid clipping. Also matches labels next to Chinese characters, common Chinese punctuation or emphasis markers, including inside code blocks; copied code may contain replacements. Run `node install.mjs install circled-numbers`, then `/reload`.

- [table-borders](pi/extensions/table-borders) (local experiment): add horizontal separators between pi-better-render body records through an in-memory patch, preserving vertical borders and cell wrapping without editing installed upstream files. Install pi-better-render first, then run `node install.mjs install table-borders`; the installer backs up and disables the package's direct entry so the patch loads it instead. Run `/reload`. See the extension README (Chinese) for trial, removal and limitations.

- [process-fold.ts](pi/extensions/process-fold.ts) (experimental): fold consecutive thinking and top-level tool calls into a process group with three content lines by default, a native-style `/process` settings menu for mode and line count, clickable fullscreen group headers, Markdown thinking details, and shortcut commands for expansion and answers-only display. Disable pi-open-tui's thinking peek when using both. Mode and line count persist as global preferences across reloads and new Pi processes. Install with `node install.mjs install process-fold`, then `/reload`. See [usage and limitations](docs/process-fold.md).

- [codex-fast.ts](pi/extensions/codex-fast.ts): use `/fast on|off|status` to toggle session-local Codex Fast requests. Adds `service_tier: "priority"` only to `openai-codex` requests without changing the model or reasoning effort. Off by default and reset on new sessions or `/reload`; `requested` does not confirm server-side acceleration, and Fast may consume subscription quota faster. Install with `node install.mjs install codex-fast`, then run `/reload` and `/fast on` in Pi.

- [thinking-down.ts](pi/extensions/thinking-down.ts): `Alt+-` lowers thinking effort, wrapping from the lowest to the highest level supported by the current model. Run `node install.mjs install thinking-down`, merge the upward shortcut as described in the [guide](docs/guide.md#thinking-effort-shortcuts), then `/reload`.

## Themes

Themes live in [pi/themes/](pi/themes). They adapt [Eva Theme](https://github.com/fisheva/Eva-Theme)'s syntax palette on top of Pi's built-in themes, with text contrast adjustments, rather than being full ports. See [provenance and adaptation](pi/themes/UPSTREAM.md) for color mappings, terminal background requirements, and licensing.

- [eva-light.json](pi/themes/eva-light.json): light theme, used by default.
- [eva-mist.json](pi/themes/eva-mist.json): light theme with blue prompts and gray-teal code blocks in pi-better-render.
- [eva-dark.json](pi/themes/eva-dark.json): dark theme.

## Verification

- Pi ADE (macOS/Linux, Node.js with TypeScript stripping): run `node --test tests/pi-ade.mjs` to check outbound metadata and privacy, and `bash tests/pi-ade-typecheck.sh` to typecheck the Pi reporter (set `PI_PACKAGE_ROOT` if Pi is not installed globally via npm). Run `PI_ADE_VSCODE_ROOT=/absolute/path/vscode-kit node --test tests/pi-ade/communication.mjs` against the actual receiver (defaults to sibling `vscode-kit`) to check terminal isolation, reconnects and snapshot compatibility. Record both checkout versions. Run VS Code type, UI and VSIX checks in `vscode-kit`. Upgrade the VS Code extension first, then the Pi reporter; the new receiver still accepts old `pid/id/cwd/phase/since` frames. The interface follows Code’s language. Before Agents is first shown per window, attention is reported only in the status bar; afterward the activity-bar badge also tracks waiting plus unread.

- `node tests/cjk-bold-compat.mjs`: check CJK bold repair, protected content, streaming prefixes, and idempotency; requires globally installed Pi or `PI_PACKAGE_ROOT`. Set `PI_BETTER_RENDER_ROOT` to additionally check pi-better-render integration.

- `node tests/table-borders.mjs` and `python3 tests/table-borders-pty.py`: verify row separators, CJK wrapping, streaming prefixes, copy-button geometry, and real Pi resize/reload behavior in both terminal modes alongside the bold patch. Requires local npm Pi and pi-better-render; PTY checks also need Python 3 and tmux. No external model requests.

- `node tests/process-fold.mjs` and `python3 tests/process-fold-pty.py`: test experimental process folding with real Pi components, both terminal modes, and live calls through a local SSE stub; no external model access. Requires local Pi, Node.js, Python 3 and tmux.

- `node tests/themes.mjs`: use the installed Pi to validate theme structure, color resolution, text contrast, and thinking-level borders; requires globally installed Pi or `PI_PACKAGE_ROOT`.

- `node tests/network-check.mjs`: check allowing, blocking, retrying, bypassing, input preservation, and local HTTP probing/timeouts; no external services, requires Node.js with TypeScript stripping support.

- `node tests/desktop-notify.mjs`: simulate both platforms to check notification arguments, timing, cancellation, and errors; requires Node.js with TypeScript stripping support and sends no real notifications.

- `node tests/codex-fast.mjs`: check Fast commands, request parameters, provider isolation, and session resets offline; requires Node.js with TypeScript stripping support and makes no external model calls.

- `node tests/thinking-down.mjs`: check shortcut configuration, reverse cycling, model-specific levels, and non-reasoning models; requires globally installed Pi or `PI_PACKAGE_ROOT`, without external model calls.

- `node tests/install.mjs`: test installation, backup, and recovery in isolated HOME directories, without network access or real global configuration changes.
- `python3 tests/install-ui-pty.py`: test menus, tree selection, back navigation, and installation/recovery through a pseudo-terminal; requires Python 3 and also uses an isolated HOME.

- `bash tests/tmux-smoke.sh`: check tmux input, completion markers, and output capture.
- `node tests/tmux-pick.mjs`: check the tmux picker; requires globally installed Pi.
- `node tests/codex-usage.mjs`: check usage commands and concurrent requests without network access; requires Node.js with TypeScript stripping support.

Tests use private tmux servers and leave existing user sessions untouched. See [verification details](docs/guide.md#verification) for coverage and interactive checks.
