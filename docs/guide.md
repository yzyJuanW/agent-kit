# Installation and Usage Guide

English | [中文](guide.zh-CN.md) · [Back to overview](../README.md)

Installation, synchronization, usage details, and verification. Run all shell commands from the repository root. Custom extensions are installed as individual files; there is currently no npm publishing or synchronization framework.

## Contents

- [Installation and synchronization](#installation-and-synchronization)
- [Using tmux](#using-tmux)
- [Verification](#verification)

## Installation and synchronization

For the [interactive installer](installer.md), run `node install.mjs install` from the repository root to select components, preview risks, and back up before applying changes. Supports macOS/Linux and Node.js 20+. `node install.mjs doctor` performs read-only checks; `node install.mjs backups` lists recovery batches.

The manual installation steps remain available below. Start in the repository root:

```bash
REPO=$(pwd -P)
mkdir -p "$HOME/.agents/skills"
ln -s "$REPO/skills/tmux" "$HOME/.agents/skills/tmux"
```

If the destination already exists, inspect it and resolve the conflict first; do not force an overwrite. Pi supports the shared `~/.agents/skills` directory. In Codex, also check that the skill is discovered and not disabled. If your Codex version does not discover the shared directory, use a symlink at `~/.codex/skills/tmux` instead of copying files. Avoid installing the same skill twice. Restart the agent after installation and confirm that it can find and load the tmux skill.

### Shared instructions

To share the root `AGENTS.md` between Pi and Codex, first compare and back up the existing `~/.pi/agent/AGENTS.md` and `~/.codex/AGENTS.md`, merging any differences you want to keep. You can then replace each file with a symlink to this repository's `AGENTS.md`.

This affects all projects, and subsequent edits to the repository file immediately change the global instructions. Use manual synchronization if you do not want that behavior. The installer's `agents-pi` and `agents-codex` components are unselected by default; replacing conflicting files requires explicit permission and a backup.

### Pi

Merge the desired keys from `pi/settings.json` into `~/.pi/agent/settings.json`, preserving other existing settings and package declarations. Run `pi update --extensions` to install/reconcile the configured packages, then restart and check that they load.

Do not symlink the global settings file into this repository: Pi writes device and update state to it. This repository stores configuration inputs, not runtime state. Package versions are currently unpinned; pin versions you have actually verified when reproducibility becomes necessary. The configured model and provider must be available on the target machine; configure authentication separately.

#### Thinking effort shortcuts

Run `node install.mjs install thinking-down` to install reverse cycling. Manually merge the desired keys from [pi/keybindings.json](../pi/keybindings.json) into `~/.pi/agent/keybindings.json`, preserving unrelated bindings. The installer installs only the extension, not the keybinding file. For bidirectional thinking controls alone, merge:

```json
{
  "app.thinking.cycle": "alt+="
}
```

After `/reload`, `Alt+=` raises effort using Pi's native action, and `Alt+-` lowers it through the extension. Both directions wrap through the levels supported by the current model. The setting replaces the default `Shift+Tab` binding without a separate unbind. Press `Alt+=` on the plus/equal key without Shift. Non-reasoning models show an informational notice.

The complete configuration also disables the external-editor shortcut and fullscreen search-next shortcuts, and changes dequeue to `Alt+Q`; these are independent, optional preferences. Inspect bindings with `/hotkeys` and manually verify both directions and wrapping in your terminal.

#### VS Code Agents sidebar

Run `node install.mjs install pi-ade` to install the Pi reporter. Install the VS Code extension separately. See [Pi ADE](https://github.com/yzyJuanW/vscode-kit/blob/main/extensions/pi-ade/README.en.md) for packaging, setup, verification and removal. Only local macOS/Linux integrated terminals are supported.

#### Blinking cursor in the VS Code terminal

`showHardwareCursor: true` in `pi/settings.json` makes Pi use the terminal's native cursor instead of its own static drawn cursor. In VS Code, also merge the following into your user `settings.json` (open it through “Preferences: Open User Settings (JSON)” in the Command Palette), preserving other existing settings:

```json
{
  "terminal.integrated.cursorBlinking": true
}
```

`editor.cursorBlinking` affects only the code editor, not the integrated terminal. After merging both settings, quit Pi and run `pi -c` to resume the current session. Focus the input box and stop typing to confirm that the cursor blinks. This repository does not modify VS Code user settings automatically.

#### Local tmux multi-picker

`tmux-pick.ts` complements the tmux skill: the extension handles local selection, while the skill guides agent operations. Requires local tmux, with no additional npm packages or fzf. Only Pi's interactive TUI is supported.

Try it from the repository root without changing global configuration:

```bash
pi -e ./pi/extensions/tmux-pick.ts --skill ./skills/tmux
```

For regular use, install a symlink after checking that the destination does not exist (do not reinstall the skill if already installed above):

```bash
REPO=$(pwd -P)
mkdir -p "$HOME/.pi/agent/extensions"
ln -s "$REPO/pi/extensions/tmux-pick.ts" "$HOME/.pi/agent/extensions/tmux-pick.ts"
```

Run `/reload` or restart Pi. Symlinks track repository changes; loading updates still requires `/reload`. Do not load both the global link and `-e` simultaneously.

Workflow:

1. Enter `/tmux-pick`. Discovery and selection make no model calls; the full list stays out of model context.
2. Move with Up/Down, toggle multiple panes with Space, confirm with Enter, or cancel with Esc. Rows show session/window/pane, program, and local directory; the current row's socket appears below. Navigation, confirmation, and cancellation respect Pi's selector keybindings.
3. Selected targets appear in a pending-tmux widget above the editor, **without changing the draft or sending anything**. Type a task such as “Use the tmux skill; run tests in terminal 1 and only inspect recent errors in terminal 2,” referring to the widget's numbers.
4. When you submit the next ordinary message (or a `/skill:tmux` skill prompt), the extension appends numbered JSON target records to that prompt and clears the pending selection. These records enter conversation context and cost input tokens. The agent must still verify identity, input state, and permission.
5. Reopening `/tmux-pick` rediscovers targets and restores still-valid checks, including querying previously specified custom sockets. Confirmation replaces the selection; Esc preserves it; confirming with all items unchecked clears it. `/tmux-clear` clears it directly.

`!`, `!!`, other local slash commands, and non-interactive messages neither attach nor consume pending targets. Pending state is memory-only and is lost on restart, `/reload`, or session replacement. `/reload` does not submit targets, but reloading clears them. Attachments are consumed during input handling; if another extension subsequently intercepts the message or the request fails, they are not automatically restored—select them again.

Discovery covers `/tmp/tmux-<uid>/`, `$TMUX_TMPDIR/tmux-<uid>/`, and the inherited `$TMUX` socket, connecting only to sockets owned by the current user. Missing conventional directories are ignored; stale sockets and query failures produce warnings while other targets remain selectable. No full-disk scans, screen-history capture, or pane input.

Temporarily include a custom socket (the whole command argument is one absolute path; do not quote it even if it contains spaces):

```text
/tmux-pick /absolute/path/to/socket
```

For multiple frequently used custom sockets, set a JSON array before starting Pi:

```bash
export PI_TMUX_SOCKETS='["/absolute/path/socket-a", "/absolute/path/socket-b"]'
pi
```

Pi inherits environment variables at startup; restart after changing them. Identical session names or pane IDs on different servers remain separate targets. Socket path aliases and multiple session views of the same pane are deduplicated. Programs and directories are local hints, not proof of SSH remote identity. There is currently no search, persistent selection, or automatic discovery of sockets at arbitrary paths.

#### Pre-send network check

```bash
node install.mjs install network-check
```

Run `/reload` or restart Pi after installing. For a temporary trial use `pi -e ./pi/extensions/network-check.ts`; do not load both copies.

Only user submissions in the TUI are checked (including submissions during a run), not RPC, non-interactive calls, extension-injected messages, continuations after tools, or local commands. Each submission sends an unauthenticated HEAD request to the current model's `baseUrl`, without prompt content, redirects, or generation calls. Any HTTP response passes, including 401, 405, 429 and 5xx; this is not a service health check. Connection errors or a 2-second timeout offer retry, bypass for this submission, or cancel and retain input; Escape cancels. Blocked prompts do not enter session history. Cancelled inline images stay in memory for the next interactive submission; reload/session replacement clears them.

The probe reuses Pi's global `fetch` proxy configuration (such as global `httpProxy`, HTTP(S)_PROXY and NO_PROXY), without switching proxies itself. Provider-scoped environment overrides, auth-resolved endpoints, custom transports and virtual-model routing can differ from the probe, so a one-time bypass remains available. Passing does not guarantee a successful model request; slow connections may frequently time out.

Manual verification: stop the proxy or disconnect Wi-Fi, submit text, and confirm the failure/timeout dialog. Cancel and check that the input remains without a new prompt in session history, then reconnect and retry. Also check image attachments and mid-run submissions in the actual TUI.

#### Desktop completion notifications

`desktop-notify.ts` supports Pi's interactive TUI on local macOS/Linux desktops only, and requires Pi with the `agent_settled` event. Standalone terminals and VS Code integrated terminals use the same system notification path. SSH / VS Code Remote notifications are not forwarded to your local computer.

```bash
node install.mjs install desktop-notify
```

After installing, run `/reload` or restart Pi, then enter `/notify-test` to check delivery without a model call. For a temporary trial, use `pi -e ./pi/extensions/desktop-notify.ts`; do not load it twice alongside an installed copy.

- macOS uses built-in `osascript` without requesting a sound. Check notification permissions and Focus settings if no banner appears; command success does not guarantee a visible banner.
- Linux uses `notify-send` with the `suppress-sound` hint and needs a running desktop notification service and accessible user D-Bus session. Install `libnotify-bin` on Ubuntu/Debian or `libnotify` on Fedora. The notification service decides whether to honor the sound hint; disable notification sounds in desktop settings if needed.
- Automatic retries, compaction, and queued continuations share one timer. Runs lasting more than 10 seconds notify once after fully settling. Cancelled runs, short runs, and non-TUI modes stay silent.
- Notifications contain only the current directory name and fixed text, never response content. Ending does not imply task success. Banner style, history retention, and lock-screen visibility depend on the OS; directory names may still appear on the lock screen.
- Missing commands or notification-service errors produce a warning inside Pi. This first version does not forward remote events, focus windows on click, or detect window focus.

Run `node tests/desktop-notify.mjs` to check simulated events and both platforms' command arguments (requires Node.js with TypeScript stripping). Confirm actual banners on each target desktop with `/notify-test`.

#### Eva light and dark themes

`pi/themes/eva-light.json` and `pi/themes/eva-dark.json` use Pi's built-in light/dark themes as a base, with blue accents, foreground colors, and HTML export page backgrounds from Eva Theme. They are not full ports. The logo and layout stay unchanged; open-tui inherits Pi's accent color.

Check for existing files with the same names first; compare and back them up before copying:

```bash
mkdir -p "$HOME/.pi/agent/themes"
cp -i pi/themes/eva-light.json pi/themes/eva-mist.json pi/themes/eva-dark.json "$HOME/.pi/agent/themes/"
```

Install the themes before merging the `theme` setting from `pi/settings.json`, which defaults to `eva-light`. Run `/reload`, then use `/settings` → Theme to select `eva-light`, `eva-mist` or `eva-dark`. To follow the terminal's light/dark appearance automatically, set `theme` to `"eva-light/eva-dark"`. Pi themes do not change the terminal's own background; choose a matching light or dark terminal palette as well.

### Codex

Merge the preferences that still apply from `codex/config.toml.example` into `~/.codex/config.toml`. Preserve the target machine's MCP, plugin, path, and account settings. Model availability depends on the actual account/provider. Do not overwrite the entire configuration file.

## Using tmux

Requirements: a local tmux installation and shell. The completion-marker example additionally uses local Python 3 to generate a random token. The remote machine does not need the skill or an agent installed.

1. Establish SSH in a local tmux pane, handling host-key confirmation and authentication yourself.
2. Tell the agent the target and permitted scope, for example:
   > Use the tmux skill to inspect the server already connected in %0 on the default socket. Analyze recent errors read-only; do not change configuration or restart services.
3. The agent observes and confirms the terminal state before operating within the approved scope. It pauses for passwords or human takeover.
4. Large output is saved to a local temporary file and searched as needed. A timeout only stops waiting; it does not automatically resend or interrupt a command.

You can also request a separate test session. The agent should immediately provide a monitoring command containing the actual socket path. A separate session does not inherit the original terminal's SSH connection.

### Limitations and safety boundaries

- The skill is an operating convention, not permission isolation, a command allowlist, or a concurrency lock. The agent retains the permissions of the user running it.
- Read-only commands can still expose sensitive information. Consider the contents before capturing output, and keep temporary files out of Git.
- SSH in a pane may disconnect and return to a local shell. Neither the prompt nor `pane_current_command` guarantees the remote host's identity.
- Screen captures are not raw logs. History may be truncated, and full-screen applications may overwrite output.
- Completion markers apply only to shell commands whose behavior is understood. They are not a general RPC mechanism or a reliable completion protocol for interactive programs.
- The user and agent coordinate turns typing into a pane. The agent does not automatically take over, interrupt, or destroy user sessions.

## Verification

Run `bash tests/tmux-smoke.sh`. The test uses a random private socket and an empty tmux configuration. It cleans up only its own test server and leaves existing user sessions untouched. It covers literal input, a unique completion marker with an exit status, large-output capture to a file, and a task continuing to completion after observation times out.

Run `node tests/tmux-pick.mjs` to check the picker (requires globally installed Pi; set `PI_PACKAGE_ROOT` to the Pi package root for a nonstandard installation). It only queries private test servers, covering cross-socket discovery, alias deduplication, identical pane IDs, diagnostics, multi-select/cancellation, widget attachments and reselection, one-shot prompt injection, local-command exclusion, session reset, untouched drafts, and narrow/CJK rendering widths. It makes no model calls.

These tests do not cover real SSH/sudo authentication, human handoffs, automatic skill discovery, or full interactive Pi loading/display. Verify those interactively after installation.
