# SF6-Lab

For game experiments, trace analysis and player-facing reports, use [sf6-training-lab](skills/sf6-training-lab/SKILL.md). It contains the operator commands, terminology and report template.

For tool maintenance, start with [README.md](README.md). Use [the protocol](docs/protocol.md) for command changes and [the deployment guide](docs/deployment.md) for installation changes. Support claims about game behavior with observations from the tested SF6 build.

- Confirm this repository's Git root before version-control operations. Do not commit, create a remote, or push unless requested.
- Before writing or reviewing Lua, read [docs/coding-style.md](docs/coding-style.md); keep annotations consistent with the implementation and protocol.
- For unattended experiments the AI may control both players. When the user explicitly participates or tests personally, reserve P1 for them and control only P2. Consult the operator skill for current CLI capabilities. Native playback and scripted input are mutually exclusive.
- Source lives here; the game directory holds deployment copies. Use the deployment manifest for install/rollback; preserve existing files and detect post-install edits.
- Follow the user's current scope for live deployment and game operation. Read docs/validation.md for completed checks and pending live checks; automated tests use temporary directories and fake adapters.
- Record game build, dependency versions, input sequence, initial settings, sampling phase, and evidence with experiments. Mock tests are not game compatibility validation.
- Keep downloaded dependencies in .deps, generated results in artifacts, and machine-specific paths in .local. Preserve third-party notices when adapting code.
- Run `python -m unittest discover -s tests -v` from this root after relevant changes; document unavailable runtime checks.
