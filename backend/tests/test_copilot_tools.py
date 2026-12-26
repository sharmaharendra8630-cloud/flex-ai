from __future__ import annotations

import base64
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import commands
import file_helper
import main
import security_tools
import system_tools
import tts
import vision_tools


class SpeechAndCommandTests(unittest.TestCase):
    def test_speech_keeps_markdown_labels_and_removes_urls(self) -> None:
        cleaned = tts.sanitize_speech_text(
            "Open [the docs](https://example.com/docs) or https://example.com/page."
        )
        self.assertEqual(cleaned, "Open the docs or")

    def test_supported_open_commands_use_fixed_urls(self) -> None:
        for phrase, expected_url in (
            ("open YouTube", "https://www.youtube.com"),
            ("open GitHub", "https://github.com"),
            ("open ChatGPT", "https://chatgpt.com"),
            ("open Maps", "https://maps.google.com"),
        ):
            with self.subTest(phrase=phrase), patch.object(commands.webbrowser, "open", return_value=True) as opened:
                self.assertIsNotNone(commands.route_local_command(phrase))
                opened.assert_called_once_with(expected_url, new=2)


class TemporaryCleanupTests(unittest.TestCase):
    def test_scan_is_read_only_and_clean_only_removes_scanned_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            candidate = root / "candidate.tmp"
            unscanned = root / "unscanned.tmp"
            candidate.write_bytes(b"candidate")
            unscanned.write_bytes(b"keep")
            old_time = time.time() - 2 * 24 * 60 * 60
            os.utime(candidate, (old_time, old_time))
            os.utime(unscanned, (old_time, old_time))

            with patch.object(system_tools, "_temporary_roots", return_value=[root]):
                scan = system_tools.scan_junk_files()
                self.assertEqual(scan["file_count"], 2)
                self.assertTrue(candidate.exists())

                result = system_tools.clean_junk_files(
                    {"files": [{"path": str(candidate), "size": candidate.stat().st_size}]}
                )

            self.assertFalse(candidate.exists())
            self.assertTrue(unscanned.exists())
            self.assertEqual(result["files_removed"], 1)
            self.assertEqual(result["bytes_freed"], len(b"candidate"))


class SystemAndSecurityTests(unittest.TestCase):
    def test_system_health_includes_requested_metrics_and_top_processes(self) -> None:
        processes = [
            Mock(
                info={
                    "pid": index,
                    "name": f"process-{index}",
                    "memory_info": Mock(rss=index * 1024**2),
                    "memory_percent": float(index),
                }
            )
            for index in range(1, 5)
        ]
        memory = Mock(used=2 * 1024**3, total=8 * 1024**3, percent=25.0)
        disk = Mock(used=3 * 1024**3, total=10 * 1024**3, percent=30.0)
        battery = Mock(percent=75.0, power_plugged=True)
        with (
            patch.object(system_tools.psutil, "virtual_memory", return_value=memory),
            patch.object(system_tools.psutil, "cpu_percent", return_value=12.5),
            patch.object(system_tools.Path, "exists", return_value=True),
            patch.object(system_tools.psutil, "disk_usage", return_value=disk),
            patch.object(system_tools.psutil, "sensors_battery", return_value=battery),
            patch.object(system_tools.psutil, "process_iter", return_value=processes),
        ):
            report = system_tools.get_system_health()

        self.assertEqual(report["cpu_percent"], 12.5)
        self.assertEqual(report["memory"]["total_gb"], 8.0)
        self.assertEqual(set(report["disks"]), {"C:\\", "E:\\"})
        self.assertEqual(report["battery"]["plugged_in"], True)
        self.assertEqual(len(report["top_processes"]), 3)
        self.assertEqual(report["top_processes"][0]["name"], "process-4")

    def test_security_report_is_compact_when_checks_are_clear(self) -> None:
        with (
            patch.object(security_tools.psutil, "net_connections", return_value=[]),
            patch.object(security_tools, "_security_product_status", return_value="Defender: on."),
            patch.object(security_tools, "_firewall_status", return_value="Firewall: on."),
            patch.object(security_tools, "_high_cpu_processes", return_value=[]),
        ):
            report = security_tools.run_security_scan()

        self.assertIn("Active outbound TCP: 0.", report)
        self.assertIn("Listening TCP ports: 0.", report)
        self.assertIn("Defender: on.", report)
        self.assertIn("Firewall: on.", report)

    def test_high_cpu_scan_excludes_system_idle_process(self) -> None:
        idle_process = Mock(pid=0, info={"name": "System Idle Process"})
        with (
            patch.object(security_tools.psutil, "process_iter", return_value=[idle_process]),
            patch.object(security_tools.psutil, "cpu_count", return_value=1),
            patch.object(security_tools.time, "sleep"),
        ):
            self.assertEqual(security_tools._high_cpu_processes(), [])

        idle_process.cpu_times.assert_not_called()


class FileHelperTests(unittest.TestCase):
    def test_voice_transcribed_extensions_are_normalized_before_search(self) -> None:
        for spoken, expected in (
            ("main dot pie", "main.py"),
            ("main dot pai", "main.py"),
            ("main dot py", "main.py"),
            ("app dot js", "app.js"),
            ("page dot html", "page.html"),
            ("data dot json", "data.json"),
            ("notes dot md", "notes.md"),
        ):
            with self.subTest(spoken=spoken):
                self.assertEqual(file_helper.normalize_spoken_extensions(spoken), expected)

    def test_file_summary_is_capped_and_scoped_to_allowed_root(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "sample.py"
            source.write_text("x" * 9000, encoding="utf-8")
            response = Mock()
            response.json.return_value = {
                "choices": [{"message": {"content": "A concise summary."}}]
            }
            with (
                patch.object(file_helper, "_allowed_roots", return_value=[root]),
                patch.dict(os.environ, {"GROQ_API_KEY": "test-key", "GROQ_MODEL": "test-model"}),
                patch.object(file_helper.httpx, "post", return_value=response) as post,
            ):
                matches = file_helper.find_file("sample.py")
                self.assertEqual(len(matches), 1)
                self.assertTrue(matches[0].samefile(source))
                summary = file_helper.read_and_summarize_file(source, "Explain this file.")

            self.assertEqual(summary, "A concise summary.")
            sent = post.call_args.kwargs["json"]["messages"][1]["content"]
            self.assertIn("truncated to 8,000 characters", sent)
            file_contents = sent.split("```\n", 1)[1].split("\n```", 1)[0]
            self.assertEqual(len(file_contents), 8000)

    def test_screen_vision_does_not_capture_without_model_configuration(self) -> None:
        with (
            patch.dict(os.environ, {"GROQ_API_KEY": "", "GROQ_VISION_MODEL": ""}),
            patch.object(vision_tools.ImageGrab, "grab", side_effect=AssertionError("must not capture")),
        ):
            reply = vision_tools.capture_and_describe_screen("read my screen")
        self.assertIn("GROQ_VISION_MODEL", reply)

    def test_screen_capture_is_removed_after_groq_analysis(self) -> None:
        captured_paths = []

        class FakeImage:
            def thumbnail(self, size: tuple[int, int]) -> None:
                if size != (1600, 1600):
                    raise AssertionError("screenshot must be downscaled safely")

            def save(self, path: str | Path, format: str, optimize: bool) -> None:
                self.assert_png_format(format)
                if not optimize:
                    raise AssertionError("screenshot should be optimized")
                captured_paths.append(Path(path))
                Path(path).write_bytes(b"temporary screenshot")

            @staticmethod
            def assert_png_format(format: str) -> None:
                if format != "PNG":
                    raise AssertionError("screenshot must be encoded as PNG")

        response = Mock()
        response.json.return_value = {
            "choices": [{"message": {"content": "A window is visible."}}]
        }

        def analyze(url: str, **kwargs):
            self.assertTrue(url.endswith("/chat/completions"))
            self.assertTrue(captured_paths[0].is_file())
            image_url = kwargs["json"]["messages"][1]["content"][1]["image_url"]["url"]
            encoded = image_url.split(",", 1)[1]
            self.assertEqual(base64.b64decode(encoded), b"temporary screenshot")
            return response

        with (
            patch.dict(
                os.environ,
                {"GROQ_API_KEY": "test-key", "GROQ_VISION_MODEL": "test-vision-model"},
            ),
            patch.object(vision_tools.ImageGrab, "grab", return_value=FakeImage()),
            patch.object(vision_tools.httpx, "post", side_effect=analyze),
        ):
            answer = vision_tools.capture_and_describe_screen("What is on screen?")

        self.assertEqual(answer, "A window is visible.")
        self.assertFalse(captured_paths[0].exists())


class CleanupConfirmationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        main.pending_cleanup.clear()
        self.memory = Mock()
        self.memory.get_recent_messages.return_value = []

    async def test_scan_never_deletes_and_next_turn_confirmation_does(self) -> None:
        scan = {
            "files": [{"path": "candidate.tmp", "size": 512}],
            "file_count": 1,
            "total_bytes": 512,
            "roots": [],
        }
        with (
            patch.object(main, "memory", self.memory),
            patch.object(main, "scan_junk_files", return_value=scan),
            patch.object(
                main,
                "clean_junk_files",
                return_value={"files_removed": 1, "bytes_freed": 512, "skipped_files": 0},
            ) as clean,
        ):
            scan_reply = await main.chat(
                main.ChatRequest(session_id="cleanup-test", message="junk files scan karo", audio=False)
            )
            clean.assert_not_called()
            self.assertIn("1", scan_reply["reply"])
            self.assertIn("Kya main in junk files ko safely clean kar doon?", scan_reply["reply"])

            confirm_reply = await main.chat(
                main.ChatRequest(session_id="cleanup-test", message="yes", audio=False)
            )

        clean.assert_called_once_with(scan)
        self.assertIn("freed", confirm_reply["reply"])
        self.assertNotIn("cleanup-test", main.pending_cleanup)

    async def test_voice_cleanup_confirmations_execute_pending_scan(self) -> None:
        scan = {
            "files": [{"path": "candidate.tmp", "size": 1}],
            "file_count": 1,
            "total_bytes": 1,
            "roots": [],
        }
        phrases = (
            "han Tumko safely delete kar do",
            "haan delete kar do",
            "yes delete",
            "yes you can safely delete",
            "saaf kar do",
            "hata do",
            "remove kar do",
            "yeah kardo",
            "okay",
            "sure",
            "kar do",
        )
        clean_result = {"files_removed": 1, "bytes_freed": 1, "skipped_files": 0}
        with (
            patch.object(main, "memory", self.memory),
            patch.object(main, "clean_junk_files", return_value=clean_result) as clean,
            patch.object(main, "get_live_context") as live_search,
            patch.object(main, "_ask_groq", new=AsyncMock()) as ask,
        ):
            replies = {}
            for index, phrase in enumerate(phrases):
                session_id = f"cleanup-confirm-{index}"
                main.pending_cleanup[session_id] = scan
                replies[phrase] = await main.chat(
                    main.ChatRequest(
                        session_id=session_id,
                        message=phrase,
                        audio=False,
                    )
                )

        self.assertEqual(clean.call_count, len(phrases))
        live_search.assert_not_called()
        ask.assert_not_called()
        self.assertFalse(main.pending_cleanup)
        self.assertIn("files safely clean कीं", replies["saaf kar do"]["reply"])
        self.assertIn("files safely clean कीं", replies["hata do"]["reply"])

    async def test_cleanup_cancellation_precedes_confirmation_words(self) -> None:
        scan = {
            "files": [{"path": "candidate.tmp", "size": 1}],
            "file_count": 1,
            "total_bytes": 1,
            "roots": [],
        }
        session_id = "cleanup-cancel-first"
        main.pending_cleanup[session_id] = scan
        with (
            patch.object(main, "memory", self.memory),
            patch.object(main, "clean_junk_files") as clean,
            patch.object(main, "get_live_context") as live_search,
            patch.object(main, "_ask_groq", new=AsyncMock()) as ask,
            self.assertLogs(main.logger, level="INFO") as captured_logs,
        ):
            reply = await main.chat(
                main.ChatRequest(
                    session_id=session_id,
                    message="No, I don't want to clean it",
                    audio=False,
                )
            )

        clean.assert_not_called()
        live_search.assert_not_called()
        ask.assert_not_called()
        self.assertNotIn(session_id, main.pending_cleanup)
        self.assertIn("no files were deleted", reply["reply"])
        self.assertIn(
            f"[CLEANUP DEBUG] session={session_id} pending=True msg=\"No, I don't want to clean it\"",
            captured_logs.output[0],
        )

    async def test_junk_keywords_route_to_scan_without_model_fallback(self) -> None:
        scan = {"files": [], "file_count": 0, "total_bytes": 0, "roots": []}
        phrases = (
            "kitni junk",
            "temporary",
            "temp",
            "cache",
            "kuda",
            "kachra",
            "clean PC",
            "clean system",
            "latest junk files",
        )
        with (
            patch.object(main, "memory", self.memory),
            patch.object(main, "scan_junk_files", return_value=scan) as scan_files,
            patch.object(main, "get_live_context") as live_search,
            patch.object(main, "_ask_groq", new=AsyncMock()) as ask,
        ):
            for index, phrase in enumerate(phrases):
                await main.chat(
                    main.ChatRequest(
                        session_id=f"junk-route-{index}",
                        message=phrase,
                        audio=False,
                    )
                )

        self.assertEqual(scan_files.call_count, len(phrases))
        live_search.assert_not_called()
        ask.assert_not_called()

    async def test_file_commands_normalize_voice_transcribed_extensions(self) -> None:
        source = Path("workspace/sample.py")
        with (
            patch.object(main, "memory", self.memory),
            patch.object(main, "find_file", return_value=[source]) as find,
            patch.object(main, "read_and_summarize_file", return_value="Summary.") as summarize,
        ):
            await main.chat(
                main.ChatRequest(
                    session_id="file-find-route",
                    message="file dhundho sample dot pie",
                    audio=False,
                )
            )
            reply = await main.chat(
                main.ChatRequest(
                    session_id="file-explain-route",
                    message="code samjhao sample dot pai",
                    audio=False,
                )
            )

        self.assertEqual(find.call_args_list[0].args[0], "sample.py")
        self.assertEqual(find.call_args_list[1].args[0], "sample.py")
        summarize.assert_called_once_with(source, "code samjhao sample dot pai")
        self.assertEqual(reply["reply"], "Summary.")

    async def test_cancellation_clears_pending_without_deletion(self) -> None:
        scan = {"files": [{"path": "candidate.tmp", "size": 1}], "file_count": 1, "total_bytes": 1, "roots": []}
        with (
            patch.object(main, "memory", self.memory),
            patch.object(main, "scan_junk_files", return_value=scan),
            patch.object(main, "clean_junk_files") as clean,
        ):
            await main.chat(
                main.ChatRequest(session_id="cancel-test", message="junk files scan karo", audio=False)
            )
            reply = await main.chat(
                main.ChatRequest(session_id="cancel-test", message="cancel", audio=False)
            )

        clean.assert_not_called()
        self.assertIn("no files were deleted", reply["reply"])
        self.assertNotIn("cancel-test", main.pending_cleanup)

    async def test_health_request_runs_scanner_and_sends_report_to_provider(self) -> None:
        health_report = {"cpu_percent": 8.0, "memory": {"percent": 40.0}}
        with (
            patch.object(main, "memory", self.memory),
            patch.object(main, "get_system_health", return_value=health_report) as collect,
            patch.object(main, "PROVIDER", "groq"),
            patch.object(main, "_ask_groq", new=AsyncMock(return_value="CPU is at 8%.")) as ask,
        ):
            reply = await main.chat(
                main.ChatRequest(session_id="health-test", message="check CPU RAM", audio=False)
            )

        collect.assert_called_once_with()
        self.assertIn('"cpu_percent": 8.0', ask.call_args.args[3])
        self.assertEqual(reply["reply"], "CPU is at 8%.")

    async def test_groq_live_context_preserves_users_single_language(self) -> None:
        response = Mock()
        response.json.return_value = {
            "choices": [{"message": {"content": "Here is the latest update."}}]
        }
        client = AsyncMock()
        client.__aenter__.return_value = client
        client.__aexit__.return_value = False
        client.post.return_value = response

        with (
            patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}),
            patch.object(main.httpx, "AsyncClient", return_value=client),
        ):
            await main._ask_groq([], "What is the latest update?", "A current news result.")

        sent_messages = client.post.call_args.kwargs["json"]["messages"]
        live_context = next(
            item["content"]
            for item in sent_messages
            if item["role"] == "system" and "live search results" in item["content"]
        )
        self.assertIn("same single language", live_context)
        self.assertNotIn("in Hindi/Hinglish", live_context)


if __name__ == "__main__":
    unittest.main()
