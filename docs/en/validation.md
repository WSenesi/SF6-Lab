# Experiment tool validation

[简体中文](../validation.md) · English

## Live test coverage

The baseline is local offline training on Steam build `25071972`. Background means the game window has lost focus and the operator can use another application. A frame in these experiments is a battle update recorded by the script, counted from 1. During hitstop, battle callbacks can advance while the fighter’s action frame stays fixed.

| Capability | Observed in game | Still to verify |
|---|---|---|
| Deployment and training entry | Manifest rollback, reinstall, and installed-file hashes passed. When the mailbox opened automatically, one native cancel returned to mode selection and training entry completed. With Steam signed in, the tool stopped and restarted the game in the background, entered training, read both configurations, and captured six advancing readiness samples. | First launch, update prompts, and login error dialogs. |
| Background input and ownership | Sampling and input completed with the window unfocused. P1’s script write count stayed at zero throughout a 13-frame P2-only sequence. | A human using the P1 controller concurrently, sustained typing in another app, and a minimized window. |
| Shared timeline | Two runs swapped the buttons and the side holding input, for 40 frames total. Both native callbacks ran and each side’s battle input matched its plan on every frame. After interrupting a separate two-sided sequence, both inputs and write counts stayed zero for the next 12 frames. | Longer combos, cancels, and interruption by a hit. |
| Absolute and relative direction | With the fighters facing each other, simultaneous forward input read back as screen right for P1 and screen left for P2. Absolute left/right, relative forward/back, and displacement were checked with P2 facing left. | Repeat the complete displacement test with P2 facing right after the conversion fix. |
| Target move | Facing either way, Ingrid first entered the specified action on frame 7. Both traces returned `triggered`. | More moves and restarts of the same action ID. |
| P2 character and controls | Modern Ingrid → Classic Ingrid → Classic Ryu → Modern Ingrid. Each switch checked the training menu, battle descriptors, active fighter and both HUDs, then resumed input testing. P1’s configuration matched its baseline. | Other character and save combinations. |
| Recording slots and guard settings | A native slot was exported. A guard value was written and restored. | Import and actual playback, the guard menu and the dummy’s response to an attack. |
| Report data | Traces include the baseline, planned and observed input, facing, action events, termination reason, and missing-field diagnostics. | Full environment and initial settings, and calibration of battle callbacks against SF6 simulation frames. |

### Super gauges, collision boxes and projectiles

With the window minimized, Modern Ingrid and Modern Ryu each spent Super from 30000 to 20000 while the other side stayed at 30000. Both fighters had five boxes at neutral. A light attack produced attack boxes. Simultaneous projectiles had distinct owners and both disappeared after frame 26. In a separate guard trial, health stayed at 10000 and the guard timer peaked at 19. A 2812-frame trace contained 38 P2 projectiles in 38 different slots, each with a continuous track. Reuse of the same slot was covered by an offline test. Reflections, collision resolution events and coordinate units still need live calibration.

## How to reproduce

From the repository root, follow the [offline quick start](../../README.en.md#offline-quick-start) for tests and the demo. Test doubles exercise the protocol, scheduling, release and deployment transactions. For live checks, record the build, tool version and both starting configurations. Use the [CLI reference (Chinese)](../../skills/sf6-training-lab/references/commands.md) and select the checks affected by the change.

| Check | Procedure and passing result |
|---|---|
| Deployment and entry | With the game closed, install and compare source, installed and manifest hashes. Run `game restart` and `game train`. Check the new handshake, both configurations and six readiness samples. Run `game stop` and verify that the target process exits. On rollback, inspect original files, other mods and experiment data. |
| Background and P1 ownership | Keep another application focused, run a P2-only sequence and operate P1 with a controller. The trace should show P1’s device input and zero P1 script writes while P2 follows the preset. Run sustained typing and minimization separately. |
| Synchronized input and release | Start neutral. Press different buttons on frame 9, hold on one side on frames 10–11, press forward on both sides on frames 12–14, and release on frames 15–20. Swap the buttons and holding side and repeat. Compare each plan, callback and battle input frame by frame. In another run, issue `stop` while both hold a direction, disable control and sample for zero inputs and writes. |
| Directions and target action | Fix starting positions. With P2 facing each way, send absolute left/right and relative forward/back. Check facing, buttons and displacement. Send a sequence with `target_action` and locate its first transition using the baseline and action trace. |
| Characters and controls | Save both configurations. Use `setup` to change P2’s controls, change fighter, and restore the original settings. At each step check the menu, both battle descriptors, actual fighter, both HUDs and P1 configuration. Repeat the same input. To check saved preferences, cold-start separately and inspect both fighters after default entry. |
| Slots and guard | Back up a slot with sufficient capacity, import and play a short preset, and check input, start delay, looping and final slot state. Change guard, check the menu and the response to an attack, then restore the original value. |
| Traces and timing | Fix positions, resources and settings. Repeat an input and compare events and missing fields. For hitstop, super freeze, pause or dropped frames, record battle callbacks and action frames together and identify the clock used. |

Use the [experiment report template (Chinese)](../../skills/sf6-training-lab/assets/experiment-report.md) to write up a run.
