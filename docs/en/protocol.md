# Local command protocol v1

[简体中文](../protocol.md) · English

Status: implementation contract for an isolated research tool. Source support and live verification are tracked separately in [validation.md](validation.md).

The bridge directory is `<game>/reframework/data/sf6_lab`. The CLI may instead use any temporary bridge directory for offline tests. REFramework paths are relative to its data directory.

Both `observe` and `sequence` accept optional boolean `capture_boxes` (default false). Both fighters expose `super_gauge_raw` each frame. With capture enabled, `p1.boxes`, `p2.boxes` and `projectiles` contain `count` and `items`. Use `count` for empty collections. Rectangles contain raw offsets, sizes and a kind (`attack`, `hurt`, `push`, `clash_candidate`, `other`). Projectile entries contain owner, capture-local track ID, slot, raw position, action ID and boxes. Continuous slot, object and team identity link observations. Reuse between samples can be indistinguishable. See `diagnostics` for read failures. Corroborate contact outcomes with health and stun.

## Transport

After publication, `send --wait`, the startup handshake and training entry handle a receipt `PermissionError` by reading the same ID again at 50 ms intervals. They allow up to five additional reads per consecutive denial within the original deadline. These retries only read the receipt. Persistent denial returns `unknown` with the command ID, consecutive read count, elapsed time, `errno` and any available `winerror`. Other read errors retain their existing handling. The `result` command remains a single lookup.

One controller owns a bridge directory at a time. A command is atomically published as `command.json` (write a temporary file, then replace). It has `schema: 1`, an ASCII `id` (letters, digits, underscore, hyphen; 1–64 characters), `op`, and an object `args`. The Lua bridge writes `responses/<id>.json`; terminal states are `completed`, `failed`, and `unknown`; `accepted` and `running` are nonterminal. Responses contain `schema`, `id`, `status`, `result` (object) or `error` (string). `unknown` means that the original execution outcome cannot be established. IDs must be new; never automatically retry a timed-out mutation.

The complete command must be valid UTF-8 JSON no larger than 1 MiB, including metadata. `Bridge.submit` validates the complete command before publishing; `make_command` only assembles the envelope. Lua independently validates commands at dispatch. Non-finite numbers and unknown envelope/operation fields are rejected.

Commands are dispatched once per ID during one script generation. Execution deduplication and response publication are separate: failed response writes remain pending, and polling retries the write without repeating the game operation. An `accepted` receipt must be persisted before an input sequence, playback, slot import, setting change, native setup, or training-entry request begins. `stop` performs cleanup directly.

On startup, Lua scans stored receipts once, including captures whose mailbox was later replaced by a `status` or `stop` command. Existing terminal responses prevent replay; old `accepted`/`running` receipts are finalized as `unknown`. A malformed receipt is preserved under `backups/` before an `unknown` recovery response replaces it; a backup failure leaves the original receipt intact. This durable terminal response releases the single-command mailbox for new commands. A startup command with no receipt is rejected as `failed` (`startup_stale_command`); it is not dispatched in the new generation. Startup read/recovery errors are retried before new command dispatch; ordinary polling does not rescan receipt history.

Captures, native setup and training entry are mutually exclusive. `setup` may end an existing capture before preparing the next experiment; `enter_training` rejects an existing capture or setup. `status`, `flow_status`, `flow_probe`, `stop`, and disabling control remain available during entry; enabling control is rejected until entry ends. A timeout or a response read/format error after publication means outcome unknown, not cancellation; the CLI reports the command ID and exits with code 3. A persisted `unknown` result also exits with code 3. Use `result`, `status`, or `stop` explicitly. Transport polling is not the battle clock.

An absent receipt is distinct from an existing empty receipt. REFramework `fs.read` can return an empty string for either; storage checks the exact response path with `fs.glob` before treating it as a malformed prior receipt.

## Operations

| op | args | Meaning |
|---|---|---|
| ping | `{}` | Bridge version/capabilities; no game mutation |
| status | `{}` | Active capture, pending setup or entry, context and counters |
| flow_status | `{}` | Read current game/UI flow and training context, including outside training |
| flow_probe | `{}` | Read current flow objects, fields and method signatures for navigation diagnosis |
| enter_training | `{}` | Explicitly request finite native navigation into offline training; leaves P2 control disabled |
| control | `enabled` (boolean) | Enable or disable experiment control through the local bridge |
| setup | One or more of `character_id`, `control_type`, `color_id`, `costume_id` | Configure P2 through native fighter selection and verify the rebuilt battle and both HUD control icons |
| observe | `frames` (1–3600), optional `metadata` object | Bounded sampling without input injection |
| sequence | `steps`, optional `direction_mode`, `target_action`, `metadata` | Use either `mask, frames` (P2 only) or `p1_mask, p2_mask, frames` (both) throughout. Masks are 0–1023. Total at most 3600 frames. |
| slots_export | `slot` (0–7) | Export one P2 character's native slot into response result |
| slots_import | `slot`, `inputs` (1–3600 masks) | Copy raw native recording-buffer values into an already allocated slot; back up replaced contents; never enter recording mode to allocate |
| play | `slot`, `frames` (1–3600), optional `metadata` | Enable only selected slot and start native playback for a bounded capture; stop and restore activation/weights afterward |
| setting_guard | `value` (integer) | Apply a runtime-validated native guard enum value; record before/after; no invented universal enum constants |
| stop | `{}` | Stop owned playback/input, interrupt a capture, or end pending setup/entry as unknown |

Shared steps require both input callbacks in each battle update. Relative directions use each player's own facing. A missing callback or a battle readback that differs from the injected value ends the sequence with a failed receipt and the partial frame in its trace. `p1_requested_mask`, `p1_applied_mask`, and `p1_applied_input_callbacks` describe P1. The unprefixed input fields and optional target still describe P2. A zero mask explicitly releases that player's buttons. Use legacy single-player steps to leave P1 untouched.

Public sequence masks use up=1, down=2, right=4, left=8. LP=16, MP=32, HP=64, LK=128, MK=256, HK=512. Reject up+down and left+right. Live `pl_input_new` / `pl_sw_new` fields use the opposite horizontal bits: left=4 and right=8; the adapter converts at the injection and sampling boundary. Native slot export/import preserves raw recording-buffer values without this conversion; slot direction semantics and playback still require live calibration.

Control defaults to disabled on load. `control {"enabled": true}` requires a confirmed offline training context and persists an accepted receipt before enabling. Subsequent P2 mutations also require an unpaused context. `control {"enabled": false}` is available in any context: it releases owned input and playback, ends an active sequence or playback capture with `control_disabled`, finalizes pending setup/entry as `unknown`, and leaves an active read-only observation running. The result contains the current status and `cleanup_errors`; cleanup failure produces a failed response. The optional in-game toggle shares the same control state. Player ownership is selected by the sequence format.

### Native training entry

If the main menu opens the mailbox during entry, the script waits until the topmost mail list accepts input, calls its native cancel event once, and records `mailbox.EventCancel` in `events`. Navigation continues from the next observed screen.

`flow_status` and `flow_probe` are read-only and require neither enabled control nor an existing training context. `flow_status` returns available `flow_map`, `main_flow`, `scene_id`, `transitioning`, `ui_flows`, `top_ui`, `ui_state`, and `training` context. Missing native objects leave their values unavailable. `flow_probe` adds descriptions of the current objects and native types; method signatures are included for inspection.

`enter_training` is a separate authorization to navigate game menus. It requires no active capture, setup or entry, disables P2 control, releases owned input/playback, and persists `accepted` before initializing entry state. Native navigation and readiness polling run only in `re.on_pre_application_entry("UpdateBehavior", ...)`; the ordinary file mailbox continues in `re.on_frame`. Character and settings confirmation accepts the values currently loaded by the game. The two sides are tracked by `TeamId`; `PlayerIndex` is an index within a team and can be 0 for both sides. Navigation ends when the request completes. Use `setup` in training to change the P2 configuration.

Entry completion requires a ready offline training context and agreement between both players' menu, training/flow fighter descriptors and actual character/control values. Consecutive completed adapter observations must also include advancing battle callback ticks. This verifies the loaded configuration; changing P2 remains the separate `setup` operation. The currently implemented navigation branches and their live coverage are recorded in [validation](validation.md).

Progress and terminal results preserve `operation="enter_training"`, `stage`, `last_snapshot`, `events`, `elapsed_seconds`, `poll_count`, and `native_request_cancellable=false` when available. Ready observations include `players`; terminal results add `reason` and `cleanup_errors`. `status.entry` exposes the pending ID, poll count and last result. Native errors, the adapter's 180-second wall-clock limit, or the core's 18000 update-poll limit produce `unknown`; limits are checked when update callbacks run. Stop, disabling control, or script shutdown also finalize pending entry as `unknown` and cancel later navigation. Already issued native requests are not rolled back. Restart recovery preserves the recorded evidence without resuming the request.

Recognized online or incompatible network modes stop entry with `failed` and `entry_unsupported_battle_mode`. Native action attempts are recorded before their calls. If a call throws, the terminal `unknown` response retains that update's available snapshot and attempted-action events; use the subsequent readback to confirm whether the game accepted the action. The failed action is not automatically retried.

The Python `game train` command submits one entry request, checks an unpaused offline status, then collects six read-only battle callback samples. It reports readiness only when samples are readable and callback ticks advance. Its client deadline is independent of Lua's entry bounds; a client timeout does not cancel a pending entry. See [lifecycle commands and result files](deployment.md#starting-stopping-and-entering-training) for operation and inspection commands.

### Sequence directions

`direction_mode` applies to the complete sequence:

| Value | Horizontal mask meaning | Conversion time |
|---|---|---|
| `absolute` (default) | 4=right, 8=left | No facing-based conversion; public-to-native conversion at injection |
| `relative_initial` | 4=forward, 8=back | Uses each controlled player's facing in the command-acceptance baseline for every step |
| `relative_current` | 4=forward, 8=back | Reads the controlled player's facing in its input hook before writing |

Vertical and attack bits retain their values. A relative sequence swaps bits 4 and 8 when the applicable facing is left, then converts public horizontal bits to native bits before writing. `relative_initial` requires a readable boolean `initial_sample.p2.rl_dir`. Live displacement checks on both sides established `rl_dir=true` as right-facing and `false` as left-facing, with native left=4/right=8. The corrected conversion still needs a full displacement check with P2 facing right; see [validation](validation.md).

Samples preserve `requested_mask` in the selected public mode and `applied_mask` as the native value written by the input hook. Raw `pl_input_new` and `pl_sw_new` remain native values. Each player's `input_directions` converts the sampled `pl_input_new` into public `absolute_mask` and `relative_mask`, plus `absolute_direction`, `relative_direction`, and `facing_right`. Direction numbers use numpad notation (5=neutral, absolute 6=right, relative 6=forward); opposing direction bits leave the numeric direction unavailable.

### Target action observation

Optional `target_action` is exactly `{"character_id": integer, "action_id": integer}`; both values range from 0 to 2147483647, and the character must match the current P2. IDs refer to native runtime values. Supply the native action ID for the move to observe.

A sequence records `initial_sample` before its first input, with `initial_sample_phase="command_acceptance/pre"`; an unsuccessful baseline read records `initial_sample_error`. Subsequent P2 action observations are compared against this baseline and each preceding sample. `action_events` records `action_changed` or `same_action_frame_reset_candidate`, with `sample_index`, `callback_tick`, `from_action_id`, `action_id`, and available `action_frame_raw`.

When a target is supplied, both the trace and terminal response contain `target_result`:

| `outcome` | Meaning |
|---|---|
| `triggered` | An observed action ID transition entered the target; first occurrence is located by `first_sample_index` and `first_callback_tick` |
| `inconclusive` | No target transition was observed, and the capture was interrupted, action observations were missing, or only a same-ID frame reset candidate was seen |
| `other_action` | A complete observation window showed another action ID transition, with no target transition |
| `not_observed` | A complete observation window showed no new action ID transition into the target |

The result also includes `target`, `observation_completed`, `action_samples_complete`, and `same_action_restart_candidate`. `observation_completed` describes the sampling window; a later cleanup error can fail the command while leaving this value true. A target ID already active in the baseline is not a new trigger. A same-ID frame reset remains a candidate until its runtime meaning is calibrated. Determining whether the input recognizer matched a command requires a separate observation of its internal state.

### Native training setup

`setup` changes P2 only and requires enabled control, a confirmed unpaused offline training context, and consistent initial menu, descriptor and actual player state. At least one argument is required. Values are integers from 0 to 2147483647, except `control_type`, which accepts only 0 (Classic) or 1 (Modern). Character IDs are further checked against the pinned ordinary roster (1–22 and 25–33) and matching `app.EPlayerType` fields; these checks do not establish ownership of a DLC character or costume.

Changing character defaults costume and color IDs to 0 unless specified. Other omitted values retain their previous settings. After successful input cleanup and a persisted `accepted` receipt, the next `UpdateBehavior` queues any P2 mode change with `MenuFunc.ChangeControlType`, requests `CharacterSelect` and applies the `tf_SelectMenu` function. The ordinary fighter selector confirms each team, using the menu's own option indices for costume and color. A request already matching the battle and both HUD glyphs completes through readback without re-entering selection.

The command returns `running` during selection and asset loading. Completion requires two matching observations with advancing battle ticks, a ready offline context, unchanged P1 configuration, and agreement among the menu, training/flow descriptors, mediator and HUD. Re-entering training resets combat state.

Results include `before`, `desired`, `requested`, `last_snapshot`, `poll_count`, `start_callback_tick`, `native_request_attempted` and `native_request_cancellable=false`. `selection_events` records scene changes and team confirmations. `hud_input_icons` in the snapshots holds the raw P1/P2 glyphs when available. On the verified build, `<TYPEICON n>` displays Classic and `<TYPEICON c>` displays Modern. Terminal replies also carry `reason`, `callback_tick` and any `cleanup_errors`.

The wait is bounded by 1800 `UpdateBehavior` polls. Timeout, stop/disable, P1 configuration changes, or a native exception end the request as `unknown` and disable control. Stopping ends future navigation. The game may finish an already submitted transition. A recovered nonterminal receipt preserves its recorded state without replay. Use a fresh readback before a new setup request.

## Results and evidence

Capture terminal results include `trace_file` (bridge-relative path), `sample_count`, and completion reason. Traces are bounded JSON documents with metadata and samples. `initial_context.character_ids` contains the detected P1/P2 character IDs; optional `control_types` contains their native `InputType` values in the same order when both are readable. Record P1 and P2 inputs/state when readable; unavailable fields remain unavailable, not zero measurements. Callback counters and action frames are recorded separately. Mapping callback ticks to simulation frames requires calibration.

Context inspection reads the native transition, asset-reload, setup and refresh flags once and exposes them as `training_state.transitioning`, `reloading`, `setup_finished`, and `refresh_requested`. Offline readiness requires false, false, true, and false respectively, plus the existing mode/object checks. Missing or unreadable flags leave the context unconfirmed. Native setup snapshots reuse this readiness decision.

Each sample carries `diagnostics`, a map from measurement path (such as `p1.vital_new`) to a read error or `unavailable`, and `data_quality`:

| data_quality | Meaning |
|---|---|
| complete | All requested measurements were read |
| partial | Both players have measurements, but some requested fields are unavailable |
| unavailable | At least one player has no readable measurements; preserve this sample and fail the capture with `sample_unavailable`. A capture stopped before its first sample also has this quality |

The trace and terminal result aggregate the worst sample quality and the first diagnostic per measurement path. Reports display field availability and diagnostics.

REFramework JSON may encode empty Lua tables as `null`. The report reader normalizes explicit empty `samples` to an array and empty `metadata` / `diagnostics` to objects; a missing `samples` field and nonempty values of the wrong container type remain invalid. `metadata` contains caller declarations; runtime baseline, context and samples remain separate evidence.

Read-only observation can run with control disabled. Completion, stop, callback errors and shutdown use the same cleanup operation. It releases the tool’s inputs and restores playback, recording failures in `cleanup_errors`. Native playback and scripted input are mutually exclusive. The bridge writes the capture buffer at completion. On context loss, the runtime stops mutation and records the interruption.

The CLI's `report` command summarizes a single trace in player terminology. It defines its clock once in the method and uses one-based recorded frames for inputs and observed events. Input durations come from `steps[].frames`; actual readbacks come from the recorded samples. It preserves the source checksum, diagnostics and raw identifiers in a technical appendix. Character-specific action labels refer to the recorded build and calibrated observations. For a multi-trial investigation, use the [operator skill and report template (Chinese)](../../skills/sf6-training-lab/SKILL.md). Timing calibration and sampling-phase checks are tracked in [validation](validation.md).
