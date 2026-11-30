# My Agent Kit

English | [中文](README.zh-CN.md)

The source of truth for my personal agent configuration: shared instructions, sanitized settings, and maintained skills. Currently, this repository includes only the tmux skill, not entire agent home directories or upstream plugin repositories.

## Contents and scope

- `AGENTS.md`: shared instructions for use across projects, not development instructions specific to this repository.
- `skills/tmux/`: a terminal-operation skill adapted from mitsuhiko/agent-stuff. See [UPSTREAM.md](skills/tmux/UPSTREAM.md) for provenance and licensing notes (in Chinese).
- `pi/settings.json`: existing third-party Pi package declarations and personal preferences. Pi installs and manages plugin source code itself.
- `codex/config.toml.example`: preferences manually selected from the local configuration, not a complete configuration backup.

Authentication data, secrets, sessions, caches, databases, terminal captures, device identifiers, and machine-specific project settings stay outside this repository. `.gitignore` is only a convenience; always review changes before committing. Add `extensions/` and a package manifest only when there are custom Pi extensions to maintain. There is currently no npm publishing or synchronization framework.

## Installation and synchronization

Run the following steps manually as needed. This repository does not modify global configuration automatically. Start in the repository root:

```bash
REPO=$(pwd -P)
mkdir -p "$HOME/.agents/skills"
ln -s "$REPO/skills/tmux" "$HOME/.agents/skills/tmux"
```

If the destination already exists, inspect it and resolve the conflict first; do not force an overwrite. Pi supports the shared `~/.agents/skills` directory. In Codex, also check that the skill is discovered and not disabled. If your Codex version does not discover the shared directory, use a symlink at `~/.codex/skills/tmux` instead of copying files. Avoid installing the same skill twice. Restart the agent after installation and confirm that it can find and load the tmux skill.

### Shared instructions

To share the root `AGENTS.md` between Pi and Codex, first compare and back up the existing `~/.pi/agent/AGENTS.md` and `~/.codex/AGENTS.md`, merging any differences you want to keep. You can then replace each file with a symlink to this repository's `AGENTS.md`.

This affects all projects, and subsequent edits to the repository file immediately change the global instructions. Use manual synchronization if you do not want that behavior. This first version has not automatically replaced any global files.

### Pi

Merge the desired keys from `pi/settings.json` into `~/.pi/agent/settings.json`, preserving other existing settings and package declarations. Run `pi update --extensions` to install/reconcile the configured packages, then restart and check that they load.

Do not symlink the global settings file into this repository: Pi writes device and update state to it. This repository stores configuration inputs, not runtime state. Package versions are currently unpinned; pin versions you have actually verified when reproducibility becomes necessary. The configured model and provider must be available on the target machine; configure authentication separately.

#### Eva light and dark themes

`pi/themes/eva-light.json` and `pi/themes/eva-dark.json` use Pi's built-in light/dark themes as a base, with blue accents, foreground colors, and HTML export page backgrounds from Eva Theme. They are not full ports. The logo and layout stay unchanged; open-tui inherits Pi's accent color.

Check for existing files with the same names first; compare and back them up before copying:

```bash
mkdir -p "$HOME/.pi/agent/themes"
cp -i pi/themes/eva-light.json pi/themes/eva-dark.json "$HOME/.pi/agent/themes/"
```

Install the themes before merging the `theme` setting from `pi/settings.json`, which defaults to `eva-light`. Run `/reload`, then use `/settings` → Theme to switch between `eva-light` and `eva-dark`. To follow the terminal's light/dark appearance automatically, set `theme` to `"eva-light/eva-dark"`. Pi themes do not change the terminal's own background; choose a matching light or dark terminal palette as well.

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

This local smoke test does not cover real SSH/sudo authentication, human handoffs, automatic skill discovery, or Pi plugin loading. Verify those interactively after installation.
