# SF6-Lab

[简体中文](README.md) · English

SF6-Lab lets an AI agent run experiments in Street Fighter 6's offline Training Mode while you use other applications. A local CLI submits the experiment, an in-game Lua script applies inputs and samples both fighters, and the CLI collects the results. Experiments run in the background without Computer Use or desktop keyboard and mouse automation.

In unattended experiments, the agent can control P1 and P2 on a shared input timeline and read back each fighter's inputs frame by frame. When you take part, you keep P1 and the agent uses the P2-only sequence format. Existing single-player sequences still control P2.

To run an experiment or analyze a saved trace, start with the [operator skill (Chinese)](skills/sf6-training-lab/SKILL.md). It covers startup, character and input references, restoring the original settings, and writing up the results with the [experiment report template (Chinese)](skills/sf6-training-lab/assets/experiment-report.md).

Clone this repository into any directory and open it as the agent's workspace. Run the commands below from the repository root containing `scripts/lab.py`. Source code and experiment definitions stay in the checkout. The deployment tool installs the game-side files into your SF6 directory. For maintenance, see [AGENTS.md](AGENTS.md).

## Capabilities and live test coverage

Live tests cover background control, short input sequences, sampling, input release, and detection of a requested action. P2 character and control changes have been tested in both directions with Ingrid and Ryu and with Modern and Classic controls. Other verified operations include exporting a recording slot, changing and restoring the guard setting, and loading the deployed scripts on startup. End-to-end verification of the right-facing input path and capture of the full experiment environment are still pending. See the [acceptance criteria](docs/en/validation.md#live-test-coverage) and [live test records](docs/en/validation.md) for the conditions and results.

| Task | What the tool does |
|---|---|
| Observe a fight | Read bridge status and sample both fighters' inputs, actions, and available state for a specified number of frames. |
| Run an input sequence | Enable control, hold and release inputs, or stop a sequence. Specify directions in screen coordinates or as forward and back relative to each fighter's facing. |
| Check whether a move came out | Capture the starting state, requested and observed inputs, action changes, and the first observation of the target action. |
| Use training dummy recordings | Export native recording slots, copy a preset into a slot with sufficient capacity, and play a selected slot for a specified number of frames. |
| Change training settings | Set a runtime-validated guard type and record the previous and resulting values. Use `setup` to change P2's character and control type, then check the training menu, battle descriptors, active fighter, and both HUD icons. |
| Manage deployment | Download and verify pinned dependencies, preview a deployment, and install with a manifest and backups for rollback. |
| Launch and enter training | Stop, start, or restart SF6. After a fresh bridge handshake, request training entry and record each stage, elapsed time, fighter settings, and readiness samples. |

Control starts disabled. Enable it with `control` in a confirmed offline training session. Native recording playback and direct scripted input are mutually exclusive. Slot import requires space already allocated in the destination slot, so importing a preset leaves P1's controller assignment intact. See the [command protocol](docs/en/protocol.md) for fields and limits.

## Unattended startup

With Steam signed in and the scripts deployed, set `$gameDir` to the directory containing `StreetFighter6.exe`. This PowerShell example restarts the game, enters training, checks readiness, and then closes the game. To run an experiment in that session, run its commands before the final `game stop`.

```powershell
$gameDir = "<path to your SF6 installation>"
python scripts/lab.py game restart --game-dir $gameDir
if ($LASTEXITCODE -eq 0) {
    python scripts/lab.py game train --game-dir $gameDir --timeout 210
}
python scripts/lab.py game stop --game-dir $gameDir
```

After entry, control stays disabled until you send `control`. Each run saves its results under `artifacts/lifecycle/<run-id>/`. If the result is `unknown`, inspect the last recorded stage with `game status` and the `flow_status` bridge command before deciding whether to stop or start a new request. To update the deployed scripts, install the update between stopping and starting the game. See the [deployment guide](docs/en/deployment.md#starting-stopping-and-entering-training).

## Offline quick start

Use Python 3.11 or later. The CLI uses the Python standard library. The offline Lua tests and demo also need `lupa`. Run these commands from the full checkout so the CLI can find `mod/`, the dependency lock file, and the test resources.

```powershell
python scripts/lab.py deps fetch
python scripts/lab.py deps verify
python -m pip install --target .deps/python -r requirements-test.txt
python -m unittest discover -s tests -v
python scripts/lab.py demo --output-dir artifacts/demo
```

`deps fetch` downloads the pinned files and verifies their hashes. Game installation is a separate step. The demo runs the Lua command state machine against a mock game adapter, exercising command handling, P2 input, sampling, and report generation. Its results are labeled `mock`.

Each run creates `artifacts/demo/run_<id>/`. Check `summary.json` for the results, `report.md` for the report, and `bridge/` for commands, responses, and raw traces. Expect four P2 input samples with values `16, 16, 0, 0`. P1 retains its initial input and P2 releases its input at the end.

Live experiments use the same CLI. After deployment and input calibration, try the [P2 light punch preset](experiments/p2-light-punch.json), which goes from neutral to light punch and back to neutral. Run `python scripts/lab.py --help` for the available commands. See the [deployment guide](docs/en/deployment.md) for installation steps.

## Documentation

| Task | Reference |
|---|---|
| Understand how the CLI and the game script work together | [Architecture and data flow](docs/en/architecture.md) |
| Install dependencies, preview an installation, or roll it back | [Deployment](docs/en/deployment.md) |
| Understand the choices behind automatic startup and training entry | [Startup and training entry research](docs/en/lifecycle-research.md) |
| Integrate another agent or write experiment commands | [Command protocol](docs/en/protocol.md) |
| Write Lua or configure editor annotations | [Lua coding style](docs/en/coding-style.md) |
| Run offline checks or reproduce live tests | [Validation](docs/en/validation.md) |
| Check dependency sources and licenses | [Third-party notices](THIRD_PARTY_NOTICES.md) |

SF6-Lab’s original code and documentation are available under the [MIT License](LICENSE). For third-party components and adapted code, see the [third-party notices](THIRD_PARTY_NOTICES.md).

Chinese is the default documentation language. English pages under `docs/en/` use the same filenames as their Chinese counterparts. When behavior changes, update command examples, protocol limits, and live coverage in both languages in the same change.

## Recording experiments

Record the game build, tool and dependency versions, characters, control types, training settings, input preset, and observed results. If a command times out, its outcome is unknown. Query its status before deciding whether to stop the run or submit another command.

In reports, `frames` measures an input duration or observation window in battle updates recorded by the script. For experiments about simulation timing, a fighter's action frames, or input sampling frequency, identify the clock used. The relationship between battle updates and SF6 simulation frames still needs live calibration. Full simulation stepping, battle-state rollback, and general-purpose training menu automation are outside the current feature set.

Generated data goes in `artifacts/`, downloaded dependencies in `.deps/`, and machine-specific configuration in `.local/`. Git ignores these directories. Keep the game installation and full game asset archives outside the repository.
