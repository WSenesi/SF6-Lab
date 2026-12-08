# Architecture and data flow

[简体中文](../architecture.md) · English

The game adapter builds on public modding references. Runtime objects and callback timing are verified against a specific SF6 build.

## How an experiment runs

```mermaid
flowchart LR
    AI[Operator or AI] --> CLI[Python CLI]
    CLI -->|Complete preset| FILE[Local file bridge]
    FILE --> LUA[Lua command state machine]
    LUA --> ADAPTER[REFramework adapter]
    ADAPTER -->|Input or native playback| GAME[Offline training]
    GAME -->|Both fighters' state| ADAPTER
    ADAPTER --> LUA
    LUA -->|Receipt and trace| FILE
    FILE --> CLI
    CLI -->|Report| AI
```

The CLI submits the entire preset or a stop command. Lua applies input and samples in game callbacks, then writes the finished trace.

## Responsibilities

| Component | Responsibilities and dependencies |
|---|---|
| Python controller | Validates and publishes commands, waits for results, writes reports and manages the game process using the standard library, Windows APIs and Steam. |
| File bridge | Stores command IDs, progress and terminal receipts, and traces in REFramework's data directory. |
| Lua runtime | Runs one experiment, deduplicates requests, controls capture boundaries, waits for setup or entry, and handles stop and completion through replaceable game and storage adapters. |
| Game adapter | Checks the runtime context, writes single- or dual-player input, accesses recordings and settings, reads both fighters, and navigates the startup flow through REFramework and SF6 objects. |
| Deployment tool | Verifies pinned files, builds the installation plan and backup manifest, and rolls back deployment. |

The CLI starts at [scripts/lab.py](../../scripts/lab.py). On the Python side, `protocol.py` validates arguments, `transport.py` handles files, `report.py` summarizes traces, and `lifecycle.py` manages processes and startup checks. The game entry is `mod/reframework/autorun/sf6_lab.lua`. Under `sf6_lab/`, `core.lua` owns command state, `game.lua` handles SDK access and hooks, `native.lua` handles slots, guard and fighter setup, `startup.lua` observes and navigates game flow, and `storage.lua` handles REFramework file operations.

Python validates at `Bridge.submit` and Lua validates on receipt. The core tracks executed commands separately from pending receipt writes. On startup it scans receipts once, backs up malformed receipts, and marks interrupted or damaged results unknown. Read failures retry before accepting new work. Completion, stop, callback errors and shutdown share cleanup: the runtime attempts input release and playback restoration independently, collecting errors in `cleanup_errors`. The entry script registers callbacks, polls commands and logs exceptions. [Transport contract](protocol.md#transport)

## From startup to training

`game start` launches via Steam and waits for a fresh bridge handshake. Executable path, PID and creation time identify the process. `game stop` attempts to stop the experiment and disable control, requests a normal exit, then terminates the same process if still running after the wait. `game restart` combines stop and start. [Deployment and lifecycle](deployment.md#starting-stopping-and-entering-training)

`game train` submits one entry request. The core manages exclusion and receipts. Before `UpdateBehavior`, `startup.lua` reads game and UI flow and issues the next native action. The file bridge can receive status and stop requests during menus where battle callbacks are absent. Subsequent updates observe each transition. The tested background route covers the title, mode selection, training, controller side, stage and both fighters’ selection and confirmation. [Live coverage](validation.md)

Entry compares both players' menus, training and flow descriptors, actual fighters and controls, and checks that battle callbacks advance. Python checks unpaused training and saves six read-only samples. Scripted input stays disabled until explicitly enabled. Stopping entry cancels later navigation. [Entry protocol](protocol.md#native-training-entry)

## Input ownership

An unattended experiment can control both fighters on one timeline. With a human on P1, use a P2-only sequence. Native playback and scripted input are mutually exclusive. On stop the tool releases its inputs and restores playback activation. The CLI and optional panel share the core's control state and cleanup. Experiment traffic uses the file bridge while the user works elsewhere. [Background checks](validation.md#how-to-reproduce)

Slot import requires sufficient allocated capacity. Playing the slot sends raw buttons through the game's input recognizer. Before playback, the adapter reads all slot activations and weights. Backup booleans accept `true/false/0/1`. An unknown value fails before mutation. Stop restores saved values.

Pause menus, global resets and some settings affect both players. For a repeatable experiment, prepare positions, resources and training settings. Record a run with a player freely operating P1 as interactive.

`setup` saves both configurations, releases previous input and applies the character-select menu during `UpdateBehavior`. It confirms selection and appearance per team, then checks both menus, training and flow descriptors, mediator values and HUD icons after battle callbacks resume. Stopping retains the last readback. [Setup protocol](protocol.md#native-training-setup)

The adapter checks the runtime type `app.battle.TrainingFlowMap` at `app.bFlowManager.m_flow_work._FlowMap`, the training manager, native training controls and both player objects. Allowed network `GameMode` names are `NONE`, `TRAINING`, and `OFFLINE_TRAINING`. The tested offline session reported `NONE`. `GameAdapter:context()` returns `training_state`: setup must be finished and transition, asset reload and refresh must be inactive. Configuration snapshots reuse this check. Player object identities and character IDs bind a capture to its context. A scene, object or fighter change interrupts the run. If old objects have expired, inspect `cleanup_errors` to see which restoration steps still need checking.

## Timing and evidence

The adapter prepares input before `app.BattleFlow.UpdateFrameMain` and samples afterward. It matches each controlled fighter by object identity and writes buttons after `nBattle.cPlayer.pl_input_sub`. New mutations require a confirmed unpaused context. Existing sequences and captures wait during pause without adding samples. On each shared frame, a missing callback or mismatched battle input ends the run and preserves that frame. Each callback reuses its own context snapshot, with fresh checks across preparation, input and sampling to detect transitions.

For hitstop, super freeze, pause and dropped frames, compare input callbacks with action frames. In short live sequences an action change was visible in the same sample. During hitstop callbacks advanced while the action frame held. [Timing checks](validation.md)

Direction modes support screen coordinates, initial facing and current facing. Public right=4/left=8 becomes native left=4/right=8 at the adapter boundary. The trace retains the request, native write and interpreted direction. The core compares the pre-input baseline and action timeline. A target already active at baseline or a same-ID frame reset alone does not confirm a new trigger. [Target action observations](protocol.md#target-action-observation)

Measurements include raw positions, action IDs and frames, input, health, Drive, hitstop, hitstun and blockstun timers when readable. Units and scaling need calibration. Unavailable fields remain missing. Character-specific resources and complete hitbox geometry are outside the current contract. Samples carry `data_quality` and `diagnostics`. The trace and terminal result retain the first error for each field. If either fighter has no readable measurements, the runtime keeps the sample and fails the capture. [Reproduction procedures](validation.md#how-to-reproduce)

## Dependencies

[REFramework](https://github.com/praydog/REFramework) provides Lua, reflection, hooks and files. [SF6_Tools](https://github.com/Wael3rd/SF6_Tools) provides reference implementations for slots, P2 input, training settings and state access. Revisions are pinned and adapted code follows the third-party notices. The manifest installs the project adapter, required loader and notices. SF6-Lab runs its own file bridge for input ownership and experiment records. The upstream JSON bridge's periodic call is commented out.
