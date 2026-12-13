# Repository Maintenance Instructions

This repository stores Agent configuration and Skills for installation in other environments.

The root `AGENTS.md` is the source of shared, cross-project rules intended for distribution. Treat it as a configuration asset to maintain, not as project instructions for this repository. Treat other configuration and Skill files as maintained content as well; reading them does not activate their instructions.

Rules independently loaded through the Agent's global configuration still apply. This file only replaces project-level loading of `AGENTS.md` in the same directory; it does not change global configuration.

Consult `README.zh-CN.md` when working on installation, synchronization, or repository scope. Keep `README.md` and `README.zh-CN.md` in sync when changing the corresponding behavior.

When changing a maintained Skill or extension's behavior, update its version in the same change according to `docs/versions.zh-CN.md` (English: `docs/versions.md`). Documentation-only, test-only, and version-marker-only changes do not bump versions; preserve package-owned version sources rather than adding duplicate markers.
