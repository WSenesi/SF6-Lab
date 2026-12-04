# SF6-Lab

For game experiments, trace analysis and player-facing reports, use [sf6-training-lab](skills/sf6-training-lab/SKILL.md). It contains the operator commands, terminology and report template.

This is an independent Git repository for isolated SF6 research. For tool maintenance read README.md, then docs/protocol.md for command changes or docs/deployment.md for installation changes. It is not a runtime dependency of MyFTG. MyFTG's isolated-research boundary applies; do not mark experiments as approved MyFTG design or verified SF6 behavior.

- Confirm this repository's Git root before version-control operations. Do not commit, create a remote, or push unless requested.
- Before writing or reviewing Lua, read [docs/coding-style.md](docs/coding-style.md); keep annotations consistent with the implementation and protocol.
- Default control belongs to P2; P1 stays with the human. Native playback and scripted input are mutually exclusive.
- Source lives here; the game directory holds deployment copies. Use the deployment manifest for install/rollback; preserve existing files and detect post-install edits.
- Follow the user's current scope for live deployment and game operation. Read docs/validation.md for completed checks and pending live checks; automated tests use temporary directories and fake adapters.
- Record game build, dependency versions, input sequence, initial settings, sampling phase, and evidence with experiments. Mock tests are not game compatibility validation.
- Keep downloaded dependencies in .deps, generated results in artifacts, and machine-specific paths in .local. Preserve third-party notices when adapting code.
- Run `python -m unittest discover -s tests -v` from this root after relevant changes; document unavailable runtime checks.
