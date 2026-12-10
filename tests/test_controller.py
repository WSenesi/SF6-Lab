from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
from sf6lab.protocol import make_command, validate_command, MAX_COMMAND_BYTES
from sf6lab.transport import Bridge, OutcomeUnknown, atomic_json
from sf6lab.report import summarize
from sf6lab.cli import main


class ControllerTests(unittest.TestCase):
    def test_rejects_player_override_and_invalid_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge = Bridge(Path(tmp))
            for args in ({"steps": [{"mask": 3, "frames": 1}]},
                         {"steps": [{"mask": 0, "frames": True}]},
                         {"steps": [{"mask": 0, "frames": 3601}]},
                         {"steps": [{"mask": 16, "frames": 1}], "player": 1}):
                with self.subTest(args=args), self.assertRaises(ValueError):
                    bridge.submit(make_command("sequence", args))
            self.assertFalse((Path(tmp) / "command.json").exists())

    def test_capture_boxes_is_an_optional_boolean_for_observe_and_sequence(self):
        for op, args in (("observe", {"frames": 1}),
                         ("sequence", {"steps": [{"mask": 0, "frames": 1}]})):
            for enabled in (False, True):
                validate_command(make_command(op, {**args, "capture_boxes": enabled}))
            with self.assertRaises(ValueError):
                validate_command(make_command(op, {**args, "capture_boxes": 1}))
        with self.assertRaises(ValueError):
            validate_command(make_command("status", {"capture_boxes": True}))

    def test_ids_cannot_escape_bridge(self):
        with tempfile.TemporaryDirectory() as tmp:
            for identifier in ("../other", ""):
                with self.subTest(identifier=identifier), self.assertRaises(ValueError):
                    Bridge(Path(tmp)).submit(make_command("ping", {}, identifier))
            self.assertFalse((Path(tmp) / "command.json").exists())

    def test_large_or_nonfinite_metadata_cannot_block_mailbox(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge = Bridge(Path(tmp))
            for metadata in ({"note": "中" * (MAX_COMMAND_BYTES // 2)}, {"score": float("nan")}):
                with self.assertRaises(ValueError):
                    bridge.submit(make_command("observe", {"frames": 1, "metadata": metadata}))
            self.assertFalse((Path(tmp) / "command.json").exists())

    def test_pending_command_cannot_be_silently_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge = Bridge(Path(tmp))
            bridge.submit(make_command("ping", {}, "first"))
            with self.assertRaises(RuntimeError):
                bridge.submit(make_command("stop", {}, "second"))
            atomic_json(Path(tmp) / "responses/first.json",
                        {"schema": 1, "id": "first", "status": "running"})
            bridge.submit(make_command("stop", {}, "second"))

    def test_response_is_addressed_and_id_is_not_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge = Bridge(Path(tmp))
            atomic_json(Path(tmp) / "responses/first.json",
                        {"schema": 1, "id": "wrong", "status": "completed"})
            with self.assertRaises(ValueError):
                bridge.response("first")
            with self.assertRaises(ValueError):
                bridge.submit(make_command("ping", {}, "first"))

    def test_timeout_is_unknown_not_retry_or_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge = Bridge(Path(tmp))
            bridge.submit(make_command("ping", {}, "first"))
            original = (Path(tmp) / "command.json").read_bytes()
            with self.assertRaises(OutcomeUnknown):
                bridge.wait("first", 0.01)
            self.assertEqual(original, (Path(tmp) / "command.json").read_bytes())

    def test_partial_response_is_not_acknowledgement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "responses").mkdir()
            (root / "responses/first.json").write_text('{"schema":')
            self.assertIsNone(Bridge(root).response("first"))
            (root / "responses/first.json").write_bytes(b'{"error":"\xe4\xb8')
            self.assertIsNone(Bridge(root).response("first"))

    def test_report_keeps_mock_evidence_and_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            atomic_json(path, {"metadata": {"evidence": "mock"}, "samples": [{}]})
            report = summarize(path)
            self.assertIn("Evidence: mock", report)
            self.assertIn("SHA-256", report)
            self.assertIn("脚本每记录一次模拟战斗更新计 1 帧", report)

    def test_report_runtime_evidence_takes_priority_over_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            atomic_json(path, {"evidence": "unverified-runtime", "metadata": {"evidence": "verified"}, "samples": []})
            self.assertIn("Evidence: unverified-runtime", summarize(path))

    def test_report_uses_recorded_frames_for_inputs_and_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            atomic_json(path, {
                "data_quality": "partial",
                "steps": [{"mask": 0, "frames": 1}, {"mask": 16, "frames": 8}],
                "initial_context": {"character_ids": [1, 1], "control_types": [0, 0]},
                "samples": [
                    {"sample_index": 1, "callback_tick": 703, "p2": {"pl_input_new": 0}},
                    {"sample_index": 2, "callback_tick": 706, "p2": {"pl_input_new": 16}},
                    {"sample_index": 3, "callback_tick": 707, "p2": {}},
                ],
                "action_events": [{"kind": "action_changed", "sample_index": 2, "action_id": 605}],
                "target_result": {"target": {"character_id": 1, "action_id": 605},
                                  "outcome": "triggered", "first_sample_index": 2},
            })
            summary = summarize(path).split("<details>")[0]
            self.assertIn("实际记录　3 帧，数据质量部分字段缺失", summary)
            self.assertIn("| 2 | 方向中立 + 轻拳 | 8 |", summary)
            self.assertIn("| 3 | 输入未记录 |", summary)
            self.assertIn("首次在第 2 帧", summary)
            self.assertIn("第 2 帧　输入为「方向中立 + 轻拳」", summary)

    def test_report_distinguishes_relative_plan_and_actual_input_on_each_side(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            atomic_json(path, {
                "metadata": {"steam_build": "25071972"},
                "initial_context": {"character_ids": [32, 1], "control_types": [1, 0]},
                "steps": [{"mask": 4, "frames": 4}], "direction_mode": "relative_current",
                "target_result": {"target": {"character_id": 1, "action_id": 13},
                                  "outcome": "other_action"},
                "samples": [
                    {"p1": {"vital_new": 10000}, "p2": {"pl_input_new": 4, "rl_dir": False, "vital_new": 10000}},
                    {"p1": {"vital_new": 9700}, "p2": {"pl_input_new": 8, "rl_dir": True}},
                    {"p1": {"vital_new": 10000}, "p2": {"pl_input_new": 8, "rl_dir": False, "vital_new": 9900}},
                    {"p2": {}},
                ],
            })
            summary = summarize(path).split("<details>")[0]
            for text in ("P1　英格丽德 · 现代", "P2　隆 · 经典", "相对当前朝向", "| 1 | 向前 | 4 |",
                         "| 1 | 屏幕向左（面向左，即向前）", "| 2 | 屏幕向右（面向右，即向前）",
                         "| 3 | 屏幕向右（面向左，即向后）", "| 4 | 输入未记录", "窗口内未切入目标动作", "P2 的目标　后退",
                         "P1 生命值　首末读数 10000 → 10000（净变化 +0），采到的最低值 9700",
                         "P2 生命值　首末读数 10000 → 9900（净变化 -100）"):
                self.assertIn(text, summary)

    def test_report_only_names_mapped_character_actions_for_the_recorded_build_and_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            for build, fighter, mode, action, button, label in (
                ("25071972", 32, 0, 605, "中拳", "站立中拳"),
                ("25071972", 32, 1, 904, "必杀技键（SP）", "轻版 Sun Shot"),
                ("25071972", 32, 1, 900, "必杀技键（SP）", "名称待核对"),
                ("25071972", 1, 1, 904, "必杀技键（SP）", "名称待核对"),
                ("other", 32, 1, 904, "键名待核对", "名称待核对"),
            ):
                with self.subTest(build=build, fighter=fighter, mode=mode, action=action):
                    atomic_json(path, {
                        "metadata": {"steam_build": build},
                        "initial_context": {"character_ids": [1, fighter], "control_types": [0, mode]},
                        "samples": [{"p2": {"pl_input_new": 32}}] * 2,
                        "action_events": [{"sample_index": 1, "kind": "action_changed", "action_id": action}],
                    })
                    summary = summarize(path).split("<details>")[0]
                    self.assertIn("| 1–2 | 方向中立 + ", summary)
                    self.assertIn(button, summary)
                    self.assertIn(label, summary)

    def test_report_reads_all_modern_buttons_in_combinations_without_inferring_a_move(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            atomic_json(path, {
                "metadata": {"steam_build": 25071972},
                "initial_context": {"character_ids": [1, 7], "control_types": [0, 1]},
                "samples": [{"p2": {"pl_input_new": 16 | 32 | 64 | 128 | 256 | 512 | 4}}],
            })
            summary = summarize(path).split("<details>")[0]
            self.assertIn("屏幕向左 + 轻攻击 + 必杀技键（SP） + 斗气格挡键 + 中攻击 + 重攻击 + 辅助键", summary)
            self.assertNotIn("斗气冲刺", summary)

    def test_report_labels_followup_stages_only_after_the_matching_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            for fighter, mode, before, after, stage in (
                (1, 0, 9, 11, "前进的后续阶段"), (1, 0, 13, 15, "后退的后续阶段"),
                (32, 1, 904, 900, "轻版 Sun Shot 的后续阶段"), (32, 1, 1, 900, "名称待核对"),
            ):
                with self.subTest(fighter=fighter, before=before, after=after):
                    atomic_json(path, {
                        "metadata": {"steam_build": "25071972"},
                        "initial_context": {"character_ids": [1, fighter], "control_types": [0, mode]},
                        "action_events": [{"sample_index": 1, "kind": "action_changed",
                                           "action_id": after, "from_action_id": before}], "samples": [{}],
                    })
                    self.assertIn(stage, summarize(path).split("<details>")[0])

    def test_report_cli_links_to_trace_from_the_output_directory(self):
        from contextlib import redirect_stdout
        import io
        import re
        from urllib.parse import unquote
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trace = root / "inputs #1" / "轨迹 (1).json"
            report = root / "results" / "nested" / "report.md"
            trace.parent.mkdir()
            atomic_json(trace, {"samples": []})
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["report", str(trace), "--output", str(report)]), 0)
            link = re.search(r"\[原始轨迹\]\(([^)]+)\)", report.read_text(encoding="utf-8")).group(1)
            self.assertTrue(link.startswith("../../"))
            self.assertEqual((report.parent / unquote(link)).resolve(), trace.resolve())

    def test_report_accepts_empty_lua_samples_after_early_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            atomic_json(path, {"evidence": "unverified-runtime", "reason": "context_lost", "samples": {}})
            report = summarize(path)
            self.assertIn("Samples: 0", report)
            self.assertIn("实际记录　0 帧", report)
            self.assertIn("context_lost", report)

    def test_report_accepts_native_json_null_empty_collections(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            for samples, count in ((None, 0), ([], 0), ([{"sample_index": 1}], 1)):
                with self.subTest(samples=samples):
                    atomic_json(path, {
                        "evidence": "unverified-runtime",
                        "samples": samples,
                        "metadata": None,
                        "diagnostics": None,
                    })
                    report = summarize(path)
                    self.assertIn(f"Samples: {count}", report)
                    self.assertIn("Evidence: unverified-runtime", report)
                    self.assertIn("None recorded.", report)
                    self.assertIn("## Metadata\n\n```json\n{}\n```", report)

    def test_report_rejects_invalid_collection_values_or_missing_samples(self):
        invalid_values = {
            "samples": (False, 0, "", {"unexpected": "value"}),
            "metadata": (False, 0, "", []),
            "diagnostics": (False, 0, "", [], {"field": None}),
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            for field, values in invalid_values.items():
                for value in values:
                    with self.subTest(field=field, value=value):
                        trace = {"samples": [], "metadata": {}, "diagnostics": {}}
                        trace[field] = value
                        atomic_json(path, trace)
                        with self.assertRaises(ValueError):
                            summarize(path)

            atomic_json(path, {"metadata": None, "diagnostics": None})
            with self.assertRaises(ValueError):
                summarize(path)

    def test_invalid_wait_cannot_publish_a_command(self):
        from contextlib import redirect_stderr
        import io
        with tempfile.TemporaryDirectory() as tmp, redirect_stderr(io.StringIO()):
            for value in ("nan", "inf", "-1"):
                self.assertEqual(main(["send", "ping", "--bridge-dir", tmp, "--wait", value]), 2)
            self.assertFalse((Path(tmp) / "command.json").exists())

    def test_dependency_verification_failure_has_nonzero_exit(self):
        from contextlib import redirect_stdout
        from unittest.mock import patch
        import io
        with patch("sf6lab.dependencies.verify_dependencies", return_value={"verified": False}), redirect_stdout(io.StringIO()):
            self.assertEqual(main(["deps", "verify"]), 1)


if __name__ == "__main__":
    unittest.main()
