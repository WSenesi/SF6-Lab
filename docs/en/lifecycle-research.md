---
document_role: research
---
# Starting SF6 and entering training

[简体中文](../lifecycle-research.md) · English

Research and implementation date: 2026-12-02. The starting condition was an existing signed-in Steam session. Login here refers to the game's title, network initialization and mode selection. For current behavior see the [protocol](protocol.md), [deployment guide](deployment.md#starting-stopping-and-entering-training) and [validation](validation.md).

## Route selected

Python launches SF6 via Steam. Lua reads UIFlowManager state and calls navigation methods identified by local native probes. Normal initialization preserves login, resource loading and DLC checks. The research found third-party fast-start mods and no official documentation for an SF6-specific `-training` argument.

A generic UIAgent confirmation had no effect on the title. The local probe identified `UIFlowTitle.FlowMain.Wait.EventDecide(false)`. Two background runs on the same deployed version completed normal login, mode selection, side, stage and both fighter confirmations, followed by configuration and sampling checks. [Entry coverage](validation.md#live-test-coverage)

## Steam and account state

- Steamworks documents `steam://run/<appid>//<command line>/` and application-side query parsing through `ISteamApps.GetLaunchCommandLine` and `GetLaunchQueryParam`. The game interprets its arguments. [Valve API](https://partner.steamgames.com/doc/api/ISteamApps#GetLaunchCommandLine)
- The SF6 replay bot's `windows/agent.py` checks for `StreetFighter6.exe` in `launch_all()` and opens `steam://rungameid/1364780` via `subprocess.Popen` on lines 138–140. [Source](https://github.com/rappzIT/sf6-replay-bot-youtube/blob/main/windows/agent.py#L133)
- Capcom specifies CAPCOM ID for online-only content. Training is under Fighting Ground → Practice. [Account information](https://game.capcom.com/manual/SF6/en/ps4/page/1/1) · [Training manual](https://game.capcom.com/manual/SF6/en/ps5/page/6/3) · [Steam listing](https://store.steampowered.com/app/1364780?l=english)

## MIT reference: SF6 Replay Bot

The reference revision of `rappzIT/sf6-replay-bot-youtube` is `8b7f3a1adc8eeea654cddd4b6acd444a88b9ae4e`. File hashes are under `startup_reference` in the [dependency lock](../../dependency-lock.json). The project automates replay playback, was tested on its author's configuration, and uses internal flow names that can change with patches. [MIT license, copyright 2026 rappzIT](https://github.com/rappzIT/sf6-replay-bot-youtube/blob/8b7f3a1adc8eeea654cddd4b6acd444a88b9ae4e/LICENSE) · [Project README](https://github.com/rappzIT/sf6-replay-bot-youtube)

| Replay bot symbol | What its implementation does |
|---|---|
| `flow_items()`, `top_flow()`, lines 145–155 | Read the full type of `app.UIFlowManager._Handles._items[0].<Param>k__BackingField` to identify a flow. |
| `re.on_pre_gui_draw_element`, `agent()`, lines 119–135 | Collect GameObjects and obtain their `app.UIAgent` components. Availability while unfocused depends on GUI updates. |
| `press(target, method)`, lines 243–252 | Schedule `a:call(method, 2)` before `UpdateBehavior`, including `InputRight`, `InputDecide` and `InputCancel`. |
| `write_key()`, lines 74–117 | Hook `InputState.Update` and `InputDeviceStateKeyboard.GetDigital`, then write `Flags` and `TriggerFrame` on `_State._Keyboard._Keys`. |
| `tick()` | Use flow name and stability time to navigate replay menus. Training has its own route. |

A local enum probe identified argument 2 as `InputDigitalFlag.Trigger`. Menu input and P2 battle input use separate entry points. The replay project uses internal Tab events and lists TRUE Faster StartUp as a startup dependency. SF6-Lab uses the title event above and ends menu navigation when training is ready. [Orchestrator source](https://github.com/rappzIT/sf6-replay-bot-youtube/blob/main/reframework/orchestrator.lua)

The sf6Access side-selection hook identified `ArrPadIconCtrl[0].get_PlayState()` values `POS_1P`, `POS_2P` and `DEFAULT`. SF6-Lab reads that state and confirms after controller 0 reaches P1. The local test exercised `POS_1P`. [SideSelectHooks.cs](https://github.com/Ali-Bueno/sf6Access/blob/main/SF6Access/Hooks/SideSelectHooks.cs)

## Fast-start candidate

MafuyuKinoshita's Nexus mod 2538 lists `fastersf6.v2.3.main_menu.zip` for the main menu, with Space to change the destination to training, and `fastersf6.v2.2.training.zip` for training by default. The page header listed 2.3 while the changelog mentioned 2.4 DLC detection/login changes and a 2.1 fix for default Ryu. Verify the actual archive version before testing. [Main-menu package](https://www.nexusmods.com/streetfighter6/mods/2538?show_file=9194&tab=files) · [Author description](https://www.nexusmods.com/streetfighter6/mods/2538?BH=0) · [Training package](https://www.nexusmods.com/streetfighter6/mods/2538?show_file=9175&tab=files) · [Changelog](https://www.nexusmods.com/streetfighter6/mods/2538)

The file listings and changelog were reviewed. Source, packaged parameters, network wait behavior and compatibility with the tested build still need checking. The author requires permission for modification or asset reuse and prohibits reuploading.

## Pinned dependencies and local observations

At revision `c7c72b6eef0c402d91158732818de7e4106a1975`, `Training_ScriptManager.lua:94` hooks `app.bBootFlow.UpdatePhaseTransition` to clear a ticker queue. [Pinned source](https://github.com/Wael3rd/SF6_Tools/blob/c7c72b6eef0c402d91158732818de7e4106a1975/reframework/autorun/Training_ScriptManager.lua#L94)

The local `native_setup_ready.json` probe covered training entry. Its observations have the following scope:

| Observation | What still needs to be established |
|---|---|
| `bFlowManager.FlowWork` exposes `_FlowMap`, `_SceneId`, `IsTransitioning`, and `bFlowBase._Phase` identifies a phase. | Meaning of each phase at title, network initialization and main menu for the running build. |
| `TrainingManager.SetFighter(FighterDesc, FighterDesc)`, `SetStage(StageDesc)` and `RequestTrainingFlow(bool)` exist. | Valid stage, parameters and required initialization. |
| Observed order: `SetFighter → RequestTrainingFlow → setupDesc → RequestTrainingFlow → SetupBattleMain`. | Parameters, full call chain and state before and after each call. |
| Early setup runs showed a menu/descriptor mismatch. | Verify actual fighters and controls after entry. [Switching coverage](validation.md#live-test-coverage) |

The [Lua entry](../../mod/reframework/autorun/sf6_lab.lua) polls the mailbox in `re.on_frame`. The [startup adapter](../../mod/reframework/autorun/sf6_lab/startup.lua) observes and navigates startup phases. Training control and setup require training readiness. After restart the controller waits for a new handshake and explicitly requests entry. [Protocol](protocol.md)

## Implementation sequence

1. Stop the experiment and disable control. Record cleanup, including an unknown outcome if the bridge disconnected.
2. Identify the executable, PID and creation time. Request normal shutdown, apply the bounded termination policy if required, and verify exit.
3. If updating, use the deployment manifest. Launch via Steam and capture the new process identity, source/installed hashes and fresh handshake.
4. Read game flow, wait for initialization and network stages, then act on recognized prompts and mode entries. Record stage, target, arguments and resulting state.
5. Enter training and check FlowMap, setup and transition flags, and agreement of both players' character and control settings.
6. End navigation, collect readable samples with advancing callbacks, then enable input for the experiment.

Windows `CloseMainWindow` requests an exit and the application may ask for confirmation. Wait for process exit after either normal closure or `Kill`. [CloseMainWindow](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.process.closemainwindow) · [Kill](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.process.kill)

Schedule native operations at a verified game update phase. REFramework advises limiting game method calls in `on_frame` and `on_draw_ui`. The reference dispatches queued actions at `UpdateBehavior`. Each launch task has one controller. Its stage log records the task, old/new process identity, source identity, timing, calls and readback discrepancies. [Callback reference](https://cursey.github.io/reframework-book/api/re.html)

## Validation sequence

1. Capture title, network, mode and training stages with `flow_status` and `flow_probe`. Distinguish UI flow, game flow and readiness, and record method arguments.
2. Restart independently and verify the new process and bridge. Sample foreground ownership through Steam launch.
3. Enter from the ready main menu with another app focused. Verify both fighters, controls and continued sampling.
4. Exercise stop → optional deploy → start → initialize → train → experiment. The research plan recommends three consecutive runs with individual evidence. Check that old experiments stay closed and navigation ends at readiness.
5. Exercise network wait, asset loading and mismatched native readback. Inspect the last stage, action and discrepancy.

When evaluating a fast-start mod, compare fighter availability, default fighter, control type and training settings against normal initialization, including DLC authorization for characters such as Ingrid.

## Open checks

Test update prompts, network exceptions and unrecognized dialogs, retaining the last stage. Check both configurations across saves and DLC combinations. Measure minimized-window callbacks and input separately from sustained typing in another application.
