---@meta
-- Editor-only data contracts. This directory is never deployed or required by Lua.
-- Serialized names mirror docs/protocol.md; optional SDK measurements are not zeroes.

---@alias SF6Lab.Operation 'ping'|'status'|'flow_status'|'flow_probe'|'enter_training'|'control'|'setup'|'observe'|'sequence'|'slots_export'|'slots_import'|'play'|'setting_guard'|'stop'
---@alias SF6Lab.ResponseStatus 'accepted'|'running'|'completed'|'failed'|'unknown'
---@alias SF6Lab.DataQuality 'complete'|'partial'|'unavailable'
---@alias SF6Lab.DirectionMode 'absolute'|'relative_initial'|'relative_current'

---@class SF6Lab.InputDirections
---@field absolute_mask integer
---@field relative_mask integer Horizontal bits mean forward/back relative to the sampled facing.
---@field absolute_direction? integer Numpad direction; absent when opposing direction bits coexist.
---@field relative_direction? integer Numpad direction with 6 meaning forward.
---@field facing_right boolean

---@class SF6Lab.TargetAction
---@field character_id integer Current P2 character ID, not a move name.
---@field action_id integer Native action ID whose new onset is being observed.

---@class SF6Lab.ActionEvent
---@field kind 'action_changed'|'same_action_frame_reset_candidate'
---@field sample_index? integer
---@field callback_tick? integer
---@field from_action_id integer
---@field action_id integer
---@field action_frame_raw? number

---@class SF6Lab.TargetActionResult
---@field target SF6Lab.TargetAction
---@field outcome 'triggered'|'not_observed'|'other_action'|'inconclusive'
---@field first_sample_index? integer
---@field first_callback_tick? integer
---@field observation_completed boolean
---@field action_samples_complete boolean
---@field same_action_restart_candidate boolean Frame rollback alone does not prove a new action onset.

---@class SF6Lab.InputStep
---@field mask? integer Legacy P2 input.
---@field p1_mask? integer Shared P1 input.
---@field p2_mask? integer Shared P2 input.
---@field frames integer Uncalibrated callback samples, not established simulation frames.

---@class SF6Lab.Command
---@field schema integer
---@field id string
---@field op SF6Lab.Operation
---@field args table<string, any> Operation-specific, validated at dispatch; see protocol.md.

---@class SF6Lab.Response
---@field schema integer
---@field id string
---@field status SF6Lab.ResponseStatus
---@field result? table
---@field error? string

---@class SF6Lab.Context
---@field offline_training boolean
---@field token? string Current scene/player/character identity; absent on failed detection.
---@field error? string
---@field mode? integer
---@field mode_name? string
---@field mode_names? table<integer, string>
---@field flow_map_type? string Active battle flow type; offline training uses app.battle.TrainingFlowMap.
---@field character_ids? integer[]
---@field control_types? integer[] Optional native app.EConfigInputType values in P1/P2 order.
---@field training_state? SF6Lab.TrainingState Readiness flags used by input admission and native setup readback.
---@field pause_bits? integer
---@field paused? boolean Missing/unknown native pause bits block game mutations.
---@field evidence? string

---@class SF6Lab.TrainingState
---@field transitioning boolean
---@field reloading boolean
---@field setup_finished boolean
---@field refresh_requested boolean

---@class SF6Lab.Capabilities
---@field battle_hook boolean
---@field input_hook boolean
---@field character_hook? boolean
---@field shared_sequence? boolean
---@field control_player? integer
---@field compatibility? string
---@field direction_mapping? string
---@field guard_values? table<integer, string>

---@class SF6Lab.Sample
---@field p1 table<string, any> Raw readable measurements; omitted fields are unavailable.
---@field p2 table<string, any>
---@field projectiles? table
---@field data_quality SF6Lab.DataQuality Quality of the requested measurements, not game compatibility.
---@field diagnostics table<string, string> Measurement path to read error or unavailable reason.
---@field input_callbacks integer
---@field applied_input_callbacks? integer
---@field native_record_state? integer
---@field callback_tick? integer
---@field sample_index? integer
---@field p1_requested_mask? integer
---@field p1_applied_mask? integer
---@field p1_applied_input_callbacks? integer
---@field requested_mask? integer
---@field applied_mask? integer Native mask last written by the input callback: left=4, right=8.
---@field evidence? string

---@class SF6Lab.SlotSnapshot
---@field slot integer Native slot index, zero-based.
---@field character_id? integer
---@field capacity integer
---@field frame integer
---@field num integer
---@field inputs integer[]
---@field valid boolean
---@field active boolean
---@field weight number

---@class SF6Lab.Capture
---@field id string
---@field op SF6Lab.Operation
---@field frames integer
---@field steps? SF6Lab.InputStep[]
---@field direction_mode? SF6Lab.DirectionMode
---@field target_action? SF6Lab.TargetAction
---@field projectile_tracks? table
---@field initial_sample? SF6Lab.Sample
---@field initial_sample_error? string
---@field slot? integer
---@field metadata table<string, any>
---@field context SF6Lab.Context
---@field samples SF6Lab.Sample[]
---@field data_quality SF6Lab.DataQuality Worst sample quality; unavailable before the first sample.
---@field diagnostics table<string, string> First read failure for each measurement path.
---@field step integer
---@field step_frames integer
---@field tick_started? boolean
---@field initial_settings? table

---@class SF6Lab.ActiveStatus
---@field id string
---@field op SF6Lab.Operation
---@field sample_count integer
---@field target_frames integer

---@class SF6Lab.Status
---@field version string
---@field enabled boolean
---@field player integer
---@field callback_ticks integer
---@field context SF6Lab.Context
---@field capabilities SF6Lab.Capabilities
---@field active? SF6Lab.ActiveStatus
---@field setup? { id: string, poll_count: integer, ready_count: integer }
---@field entry? { id: string, poll_count: integer, last_result: table<string, any> }
---@field cleanup_errors? string[] Present in stop results.

---@class SF6Lab.SetupPlan
---@field selection SF6Lab.EntryNavigation? Active native fighter-selection visit.
---@field before table Native configuration and readiness snapshot before the request.
---@field desired table Preserved P1 and requested P2 configurations.
---@field requested table<string, integer> Only the fields explicitly requested by the command.

---@class SF6Lab.SetupCheck
---@field ready boolean
---@field matched boolean
---@field p1_preserved boolean
---@field snapshot table Current native configuration and readiness evidence.

---@class SF6Lab.PendingSetup
---@field id string
---@field plan SF6Lab.SetupPlan
---@field poll_count integer UpdateBehavior polls, independent of battle callbacks.
---@field ready_count integer Consecutive matching ready observations.
---@field ready_callback_tick? integer First callback tick of the current ready streak.
---@field start_callback_tick integer
---@field native_request_attempted boolean An adapter failure may occur before the native request is issued.
---@field last_snapshot? table

---@class SF6Lab.EntryUpdate
---@field status 'running'|'completed'|'failed'|'unknown'
---@field result? table<string, any> Stage, events and last observed flow state.
---@field error? string

---@class SF6Lab.PendingEntry
---@field id string
---@field state? table Adapter-owned navigation state; last_result retains current evidence before native calls. Never serialized directly.
---@field poll_count integer UpdateBehavior callbacks, not elapsed wall time.
---@field ready_callback_tick? integer First completed adapter observation; completion requires a later battle tick.
---@field last_result table<string, any>


-- Structural contracts shared by the live adapter and the offline test doubles.
-- Concrete classes keep their own state fields next to the implementation.
---@class SF6Lab.GamePort
---@field context fun(self: SF6Lab.GamePort): SF6Lab.Context
---@field capabilities fun(self: SF6Lab.GamePort): SF6Lab.Capabilities
---@field set_input fun(self: SF6Lab.GamePort, input_mask: integer, direction_mode?: SF6Lab.DirectionMode, initial_facing?: boolean, p1_mask?: integer, p1_facing?: boolean)
---@field input_confirmed fun(self: SF6Lab.GamePort): boolean
---@field release_input fun(self: SF6Lab.GamePort)
---@field sample fun(self: SF6Lab.GamePort, projectile_tracks?: table): SF6Lab.Sample
---@field playback_idle fun(self: SF6Lab.GamePort): boolean
---@field export_slot fun(self: SF6Lab.GamePort, slot_index: integer): SF6Lab.SlotSnapshot
---@field import_slot fun(self: SF6Lab.GamePort, slot_index: integer, inputs: integer[])
---@field restore_slot fun(self: SF6Lab.GamePort, slot_index: integer, snapshot: SF6Lab.SlotSnapshot)
---@field start_playback fun(self: SF6Lab.GamePort, slot_index: integer): table
---@field stop_playback fun(self: SF6Lab.GamePort)
---@field get_guard fun(self: SF6Lab.GamePort): integer
---@field guard_values fun(self: SF6Lab.GamePort): table<integer, string>
---@field set_guard fun(self: SF6Lab.GamePort, guard_type: integer)
---@field prepare_setup fun(self: SF6Lab.GamePort, arguments: table<string, integer>): SF6Lab.SetupPlan
---@field apply_setup fun(self: SF6Lab.GamePort, plan: SF6Lab.SetupPlan)
---@field check_setup fun(self: SF6Lab.GamePort, plan: SF6Lab.SetupPlan): SF6Lab.SetupCheck
---@field flow_status fun(self: SF6Lab.GamePort): table<string, any>
---@field flow_probe fun(self: SF6Lab.GamePort): table<string, any>
---@field begin_entry fun(self: SF6Lab.GamePort): table Initializes navigation without issuing game actions.
---@field poll_entry fun(self: SF6Lab.GamePort, state: table): SF6Lab.EntryUpdate Runs only during UpdateBehavior.
---@field cancel_entry fun(self: SF6Lab.GamePort, state: table) Stops later navigation; does not undo issued native actions.

---@class SF6Lab.StoragePort
---@field list_response_ids fun(self: SF6Lab.StoragePort): string[] Startup receipt enumeration.
---@field read_response fun(self: SF6Lab.StoragePort, command_id: string): SF6Lab.Response?
---@field write_response fun(self: SF6Lab.StoragePort, command_id: string, response: SF6Lab.Response): string?
---@field write_trace fun(self: SF6Lab.StoragePort, command_id: string, trace: table): string
---@field write_backup fun(self: SF6Lab.StoragePort, command_id: string, backup: table): string
