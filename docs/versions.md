# Skill and extension versions

English | [中文](versions.zh-CN.md) · [Installer](installer.md)

## Convention

Repository-maintained skills and Pi extensions have independent `major.minor.patch` versions: three nonnegative integers without leading zeros, `v`, prerelease, or build suffixes. Initial functionality starts at `0.1.0`; compatible features increment minor and reset patch; fixes increment patch. Incompatible behavior or interface changes increment major and reset the other fields, an explicit repository rule even for `0.x` components. Documentation-only, test-only, and version-marker-only changes do not bump versions.

- Directory resources (currently `skills/tmux` and `pi/extensions/table-borders`): a root `VERSION` file.
- Single-file extensions: a first-line `// @version X.Y.Z` marker. For `cjk-bold-compat`, the marker in `index.ts` also covers the accompanying `README.md`.
- VS Code extensions retain `package.json` as their sole version source. The `vscode/pi-ade` copy in this repository keeps its existing `0.2.0`; it does not claim the newer version in the separate `vscode-kit` repository. VSIX / VS Code manages it, outside `install.mjs` replacement rules.
- Pi/npm continues to manage third-party package versions. Themes, preferences, and AGENTS.md are outside this versioning scope.

Update the component's version source in the same change as behavior updates. Installation does not require Git, and versions are not automatically incremented by commit count. `node install.mjs list` shows installable local skill / Pi extension versions. Versions declare release order, not content integrity: upgrades and adoption of unversioned resources overwrite local edits, with backups first. Same-version content differences remain conflicts.

## Initial baseline inferred from Git

These are retrospective labels, not claims that these versions were previously published. Each component's path history and relevant diffs were inspected. Feature releases absorb earlier fixes, so versions are not simply commit counts.

| Component | Current version | History (chronological) |
|---|---|---|
| tmux skill | 0.2.0 | `33684d9` initial; `ec8951c` adds handling of locally selected pane targets |
| tmux-pick | 0.2.0 | `ec8951c` initial; `2e9698e` attaches targets on submission |
| skill-mentions | 0.2.0 | `0774223` initial; `09f2d56` multiple skill references |
| codex-usage | 0.2.0 | `0f30655` initial; `f636628` hide and refresh commands |
| desktop-notify | 0.2.0 | `d54ef6c` initial; `45fe56b` byte-hint fix (0.1.1); `540bd28` task summaries |
| sudo-terminal | 0.1.0 | `f6a029b` initial |
| network-check | 0.1.1 | `7a540f6` initial; `ed71203` timeout adjusted from 2 to 5 seconds |
| process-fold | 0.1.1 | `670a59e` initial; `a42dcad` strips Markdown decorations from folded previews |
| cjk-bold-compat | 0.1.0 | `91eaccc` initial |
| codex-fast | 0.1.0 | `827f9e8` initial |
| table-borders | 0.1.0 | `d12231e` initial |
| pi-ade (Pi side) | 0.2.0 | `496532c` initial; `702360f` waiting-state fix (0.1.1); `4d346e2` session name and active codemode reporting |
| pi-ade (repository VS Code copy) | 0.2.0 (existing value retained) | `496532c` initial; `702360f` fixes; `c81b39f` native session indicators and related updates already use 0.2.0; `446b44f` welcome text retains it |

## Installation policy

Compare versions carried by the actual source and target resources, not installation receipts. Every file in a component shares one decision. Backups and restore preserve both version markers and original contents.

| Target state | Behavior |
|---|---|
| Absent | Normal installation |
| Repository version is newer | Allow replacement without extra conflict approval |
| Existing resource has no version | Show a note and allow replacement without `--replace` |
| Repository version is older | Warn; require typing `yes` in a terminal. Neither `--yes` nor `--replace` bypasses this; noninteractive execution is blocked |
| Same version and contents | Skip |
| Same version, different contents or copy/symlink mode | Existing conflict approval (menu choice or `--replace`) |
| Marker present but malformed | Block until manually corrected |

“Allow replacement” waives only extra conflict approval. Ordinary final confirmation, menu typed `yes`, dependency and path checks, and backups before mutation still apply. Restore continues to check recorded contents and subsequent edits, without applying installation version rules to block restoring older versions. Legacy tmux location migration still requires separate conflict approval.

Symlinks follow repository changes immediately and do not pin installed versions. An unchanged link needs no reinstall; switching repository versions does not trigger installer downgrade confirmation. Use the default copy mode for version pinning and downgrade protection. Version comparison is not an integrity or security check.
