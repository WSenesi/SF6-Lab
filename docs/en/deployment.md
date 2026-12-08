# Deployment and rollback

[简体中文](../deployment.md) · English

Use this guide to install the game-side files, start or stop SF6, and connect the CLI to the file bridge. See [validation](validation.md) for live coverage.

## Source and installed files

The Python controller runs from the checkout. Deployment copies the pinned REFramework loader, this project's Lua files and third-party notices into the selected game installation.

```text
<game>/
├─ StreetFighter6.exe
├─ dinput8.dll
└─ reframework/
   ├─ autorun/          # sf6_lab.lua entry point and sf6_lab/ modules
   └─ data/sf6_lab/     # notices, commands, responses, and traces
```

REFramework loads Lua from `reframework/autorun` on startup. Its ScriptRunner also supports manual loading through **Run Script**. [REFramework loading guide](https://cursey.github.io/reframework-book/#loading-a-script)

To update Lua, exit the game, roll back the old installation using its manifest, install the new version, then restart. The automatic entry point is `reframework/autorun/sf6_lab.lua`. Use `status` to inspect the context and hooks before enabling control. Control starts disabled. The optional **SF6 Lab** panel exposes status, enable and stop controls.

## Dependencies

Run these commands from the repository root. Downloads go under the ignored `.deps/` directory. The [dependency lock](../../dependency-lock.json) records upstream URLs, pinned revisions and SHA-256 hashes. Deployment verifies the loader again.

```powershell
python scripts/lab.py deps fetch
python scripts/lab.py deps verify
```

Archives are stored in `.deps/downloads/`, the extracted loader in `.deps/reframework/dinput8.dll`, and reference code in `.deps/sf6_tools/`. Verification checks the downloads and extracted DLL. Fetch again to restore the reference source. The loader comes from the unified `REFramework.zip`. SF6_Tools source is available for implementation and license review. The deployment manifest identifies the files actually installed. [Pinned release](https://github.com/praydog/REFramework-nightly/releases/tag/nightly-01451-22c713cef9372b918c08d3c0550fcec0ea6714e4)

## Install or roll back

1. Fetch and verify dependencies.
2. Close SF6 and preview the destination and files.
3. Install. The tool backs up existing files that it replaces.
4. Start SF6 and inspect read-only status before enabling control. [Live checks](validation.md)
5. Close SF6 before rollback. The tool checks for edits since installation, restores backups and removes files it added.

Set the game directory explicitly. Preview and inspect with:

```powershell
$gameDir = "<path to your SF6 installation>"
python scripts/lab.py deploy plan --game-dir $gameDir
python scripts/lab.py deploy status --game-dir $gameDir
```

Install with:

```powershell
python scripts/lab.py deploy install --game-dir $gameDir
```

Roll back with:

```powershell
python scripts/lab.py deploy rollback --game-dir $gameDir
```

The destination must contain `StreetFighter6.exe`. Deployment paths must be free of symlinks and junctions. Keep `.local/deployments/<game-path-digest>/manifest.json` and its sibling `backups/<transaction-id>/` for rollback. An interrupted installation attempts recovery. If recovery fails, retain the manifest and backups and compare the plan with the target files. Roll back an active deployment before upgrading.

The plan checks the entry point and required modules, including `sf6_lab/startup.lua`, and lists the `responses`, `traces` and `backups` directories under `reframework/data/sf6_lab/`. Rollback preserves these directories and experiment data. Supply machine-specific paths through local configuration or arguments. For in-game changes, the import receipt's `backup_file` identifies the original slot data, and the setting receipt contains the original guard value.

## Starting, stopping and entering training

On Windows, sign in to Steam and deploy the game scripts. Pass the SF6 directory via `--game-dir`. The tool looks up Steam in the current user's registry or accepts `--steam-exe <path to Steam.exe>`. It launches `steam://run/1364780` and navigates using game callbacks while you use the desktop.

| Command | Completion condition |
|---|---|
| `game status` | Reports matching process identity and, when running, bridge status. |
| `game start` | Connects to the existing process or launches once and waits for a fresh `ping` response. |
| `game stop` | Attempts experiment cleanup and disables control, requests a normal exit, then terminates the same process if needed and verifies exit. |
| `game restart` | Stops, starts and completes the new handshake. |
| `game train` | Submits one `enter_training`, checks unpaused training and reads six samples with advancing battle ticks. |

The process is identified by executable path, PID and creation time. Ambiguous matches or a changed identity fail the operation. If the bridge disconnects, shutdown can still close the identified process and records unconfirmed cleanup. If initialization rejects the handshake as stale, the CLI retries a read-only `ping` with a new ID. Old experiments stay closed.

```powershell
python scripts/lab.py game status --game-dir $gameDir
python scripts/lab.py game start --game-dir $gameDir --timeout 120
python scripts/lab.py game train --game-dir $gameDir --timeout 210
```

The 210-second wait allows for Lua’s 180-second entry limit plus readback and sampling. Entry leaves control disabled. Recognized online or incompatible modes fail the request. Unrecognized stages retain the last state while waiting. For shutdown or a fresh launch:

```powershell
python scripts/lab.py game stop --game-dir $gameDir --timeout 30
python scripts/lab.py game restart --game-dir $gameDir --timeout 150
```

Each operation writes `artifacts/lifecycle/<run-id>/result.json` with stages, timings, process identity, receipts, source hashes and foreground-window samples. Change the output root with `--output-dir`. `all_samples_background` requires readable foreground samples that all identify another window. Training entry saves six battle callback samples in `ready_trace.json`. Their relationship to simulation frames still needs calibration.

The client wait defaults to 120 seconds via `--timeout`. Process system calls have separate bounded waits. A client timeout returns `unknown` and the command ID. The entry request can continue. Inspect it with `result` or `send flow_status`, cancel subsequent navigation with `send stop`, or close SF6 with `game stop`. [Training entry protocol](protocol.md#native-training-entry)

## Connecting to the loaded bridge

Read status first to check the context, required hooks and available operations. Resume training before sending mutations. A paused or unknown pause state rejects them. On reload, the script recovers stale `accepted` or `running` receipts as `unknown`, backing up malformed receipts first. Inspect old results and use a fresh ID for a new experiment.

```powershell
$bridgeDir = Join-Path $gameDir "reframework/data/sf6_lab"
python scripts/lab.py send status --bridge-dir $bridgeDir --wait 5
python scripts/lab.py send control --args '{"enabled": true}' --bridge-dir $bridgeDir --wait 5
python scripts/lab.py send setup --args '{"character_id":1,"control_type":0}' --bridge-dir $bridgeDir --wait 60
python scripts/lab.py send sequence --args-file experiments/p2-light-punch.json --bridge-dir $bridgeDir --wait 10
python scripts/lab.py send control --args '{"enabled": false}' --bridge-dir $bridgeDir --wait 5
```

This example selects Classic Ryu for P2. Wait for `setup` to return `completed` before sending the sequence. Omit `character_id` to change controls alone. To restore P2, take the character, control type, color and costume IDs from the second player's `menu` in `result.before.players` and pass them to `setup`.

Timeouts, read errors after publication and persisted `unknown` responses return exit code 3. Query `result <command-id> --bridge-dir $bridgeDir` before submitting another mutation. To stop, send `send stop --bridge-dir $bridgeDir --wait 5`. The game script processes it on its next poll. Failed receipt writes are retried without rerunning the operation.

Resolve `trace_file` relative to the bridge directory. Run `python scripts/lab.py report <trace-path> --output artifacts/report.md` for a summary with evidence labels and file hash. Record the game build, starting conditions and interpretation alongside the report.
