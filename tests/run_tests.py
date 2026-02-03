# This code is written with the help of AI Cursor
import os
import sys
import subprocess
import tempfile
import threading
import time
import unittest
import random
import copy
import re
from pathlib import Path

SUBMISSION_DIR = Path(__file__).resolve().parents[1]
if str(SUBMISSION_DIR) not in sys.path:
    sys.path.insert(0, str(SUBMISSION_DIR))

import client as submission_client
import server as submission_server
import questions as submission_questions


class TestConfigValidation(unittest.TestCase):
    """Validate client and server configuration error handling."""

    @classmethod
    def setUpClass(cls):
        print("\n\n=== CONFIG VALIDATION TESTS ===\n" + "="*35)
        # tests/run_tests.py location: submission/tests/
        cls.submission_dir = Path(__file__).resolve().parents[1]
        cls.client_path = cls.submission_dir / "client.py"
        cls.server_path = cls.submission_dir / "server.py"

    def run_proc(self, args: list[str]) -> tuple[int, str, str]:
        proc = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(self.submission_dir),
        )
        out, err = proc.communicate(timeout=5)
        return proc.returncode, out, err

    # Client config error tests
    def test_client_missing_config_arg(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        code, out, err = self.run_proc([sys.executable, str(self.client_path)])
        self.assertNotEqual(code, 0)
        self.assertIn("client.py: Configuration not provided", err)

    def test_client_missing_flag(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        code, out, err = self.run_proc([sys.executable, str(self.client_path), "config.json"])
        self.assertNotEqual(code, 0)
        self.assertIn("client.py: Configuration not provided", err)

    def test_client_missing_file(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        missing = self.submission_dir / "does_not_exist.json"
        code, out, err = self.run_proc([sys.executable, str(self.client_path), "--config", str(missing)])
        self.assertNotEqual(code, 0)
        self.assertIn("client.py: File", err)

    def test_client_ai_missing_ollama_config(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        config_data = {
            "username": "ai-user",
            "client_mode": "ai"
        }
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".json") as tf:
            import json as _json
            _json.dump(config_data, tf)
            tf_path = tf.name
        try:
            code, out, err = self.run_proc([sys.executable, str(self.client_path), "--config", tf_path])
            self.assertNotEqual(code, 0)
            self.assertIn("client.py: Missing values for Ollama configuration", err)
        finally:
            try:
                os.remove(tf_path)
            except Exception:
                pass

    # Server config error tests
    def test_server_missing_config_arg(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        code, out, err = self.run_proc([sys.executable, str(self.server_path)])
        self.assertNotEqual(code, 0)
        self.assertIn("server.py: Configuration not provided", err)

    def test_server_missing_flag(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        code, out, err = self.run_proc([sys.executable, str(self.server_path), "config.json"])
        self.assertNotEqual(code, 0)
        self.assertIn("server.py: Configuration not provided", err)

    def test_server_missing_file(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        missing = self.submission_dir / "does_not_exist.json"
        code, out, err = self.run_proc([sys.executable, str(self.server_path), "--config", str(missing)])
        self.assertNotEqual(code, 0)
        self.assertIn("server.py: File", err)


class TestEndToEndGameModes(unittest.TestCase):
    """Exercise auto and you client modes through full game runs."""
    
    @classmethod
    def setUpClass(cls):
        print("\n\n=== END-TO-END GAME MODES ===\n" + "="*35)
        cls.submission_dir = Path(__file__).resolve().parents[1]
        cls.server_path = cls.submission_dir / "server.py"
        cls.client_path = cls.submission_dir / "client.py"
        cls.tests_dir = Path(__file__).resolve().parent
        cls.server_cfg = cls.tests_dir / "server_config.json"
        cls.client_auto_cfg = cls.tests_dir / "client_auto_config.json"
        cls.client_you_cfg = cls.tests_dir / "client_you_config.json"
        cls.client_you_random_script = cls.tests_dir / "client_you_mode_random.in"
        cls.client_you_random_expected = cls.tests_dir / "client_you_mode_random.expected"
        cls.client_you_random_actual = cls.tests_dir / "client_you_mode_random.actual"
        cls.client_you_random_config = cls.tests_dir / "client_you_mode_random.config"
    
    def setUp(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        self.server = None
        self.client = None
        self._streams_to_close = []
    
    def tearDown(self):
        if self.client and self.client.poll() is None:
            try:
                self.client.stdin.write("EXIT\n")
                self.client.stdin.flush()
                time.sleep(0.1)
            except Exception:
                pass
            try:
                self.client.terminate()
                self.client.wait(timeout=2)
            except Exception:
                try:
                    self.client.kill()
                except Exception:
                    pass
        # Close client stdio pipes
        if self.client:
            for pipe in (self.client.stdin, self.client.stdout, self.client.stderr):
                try:
                    if pipe:
                        pipe.close()
                except Exception:
                    pass

        if self.server and self.server.poll() is None:
            try:
                self.server.terminate()
                self.server.wait(timeout=2)
            except Exception:
                try:
                    self.server.kill()
                except Exception:
                    pass
        # Close server stdio pipes
        if self.server:
            for pipe in (self.server.stdout, self.server.stderr):
                try:
                    if pipe:
                        pipe.close()
                except Exception:
                    pass
    
    def test_auto_mode_full_game(self):
        """Auto mode connects, answers automatically, and finishes the game."""
        # Start server
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        self.server = subprocess.Popen(
            [sys.executable, str(self.server_path), "--config", str(self.server_cfg)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(self.submission_dir),
            env=env,
        )
        time.sleep(0.5)  # Give server time to bind
        
        # Start client
        self.client = subprocess.Popen(
            [sys.executable, str(self.client_path), "--config", str(self.client_auto_cfg)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(self.submission_dir),
            env=env,
        )
        
        # Connect
        self.client.stdin.write("CONNECT localhost:7777\n")
        self.client.stdin.flush()
        
        # Wait a moment to see if connection succeeds
        time.sleep(0.2)
        
        # Monitor stderr for errors (non-blocking)
        client_stderr_lines = []
        server_stderr_lines = []
        
        def read_stderr(stderr_pipe, lines_list, name):
            try:
                for line in iter(stderr_pipe.readline, ''):
                    if line:
                        lines_list.append(line.rstrip())
            except Exception:
                pass
        
        client_stderr_thread = threading.Thread(
            target=read_stderr, 
            args=(self.client.stderr, client_stderr_lines, "client"),
            daemon=True
        )
        client_stderr_thread.start()
        
        server_stderr_thread = threading.Thread(
            target=read_stderr,
            args=(self.server.stderr, server_stderr_lines, "server"),
            daemon=True
        )
        server_stderr_thread.start()
        
        # Collect output using background thread to avoid blocking
        output_lines = []
        output_complete = threading.Event()
        line_count = [0]  # Use list to allow modification in nested function
        
        def read_stdout(stdout_pipe, lines_list, complete_event):
            try:
                for line in iter(stdout_pipe.readline, ''):
                    if line:
                        lines_list.append(line)
                        line_count[0] += 1
                        if "Final standings:" in line:
                            try:
                                extra = stdout_pipe.read(200)
                                if extra:
                                    lines_list.append(extra)
                            except Exception:
                                pass
                            complete_event.set()
                            break
            except Exception:
                pass
            finally:
                complete_event.set()
        
        stdout_thread = threading.Thread(
            target=read_stdout,
            args=(self.client.stdout, output_lines, output_complete),
            daemon=True
        )
        stdout_thread.start()
        
        # Monitor for completion or timeout
        deadline = time.time() + 60
        last_line_count = 0
        last_activity = time.time()
        
        while time.time() < deadline and not output_complete.is_set():
            time.sleep(0.1)
            
            # Check process status
            if self.client.poll() is not None:
                break
            
            if self.server.poll() is not None:
                break
            
            # Check if we're making progress
            if line_count[0] > last_line_count:
                last_activity = time.time()
                last_line_count = line_count[0]
            elif time.time() - last_activity > 10 and line_count[0] == 0:
                # No output received after 10 seconds, break
                break
        
        # Allow reader thread to drain any remaining output briefly
        stdout_thread.join(timeout=0.5)
        
        output = "".join(output_lines)
        
        # Verify basic game flow
        self.assertIn("Game starts", output, "Should receive READY message")
        self.assertIn("Question 1", output, "Should receive first question")
        self.assertIn("Final standings:", output, "Should receive final standings")

        if client_stderr_lines:
            self.fail(f"Auto-mode client stderr not empty: {'; '.join(client_stderr_lines)}")
        if server_stderr_lines:
            self.fail(f"Server stderr during auto-mode test not empty: {'; '.join(server_stderr_lines)}")

    def test_you_mode_random_answers(self):
        """You mode uses scripted input and random answers to finish the game."""
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"

        rng = random.Random(1337)

        # Start server
        self.server = subprocess.Popen(
            [sys.executable, str(self.server_path), "--config", str(self.server_cfg)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(self.submission_dir),
            env=env,
        )
        time.sleep(0.5)

        client_config_path = self.client_you_cfg
        if self.client_you_random_config.exists():
            override_value = self.client_you_random_config.read_text(encoding="utf-8").strip()
            if override_value:
                override_path = Path(override_value)
                if not override_path.is_absolute():
                    override_path = self.tests_dir / override_path
                if override_path.exists():
                    client_config_path = override_path

        # Start client
        self.client = subprocess.Popen(
            [sys.executable, str(self.client_path), "--config", str(client_config_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(self.submission_dir),
            env=env,
        )

        stdin_lock = threading.Lock()

        def safe_write(command: str):
            if not self.client or self.client.stdin is None:
                return
            with stdin_lock:
                try:
                    self.client.stdin.write(command)
                    self.client.stdin.flush()
                except Exception:
                    pass

        if not self.client_you_random_script.exists():
            self.fail("Missing script file client_you_mode_random.in for you-mode test")

        if not self.client_you_random_config.exists():
            self.fail("Missing config override client_you_mode_random.config for you-mode test")

        script_lines = [line.strip() for line in self.client_you_random_script.read_text().splitlines() if line.strip() and not line.strip().startswith("#")]

        exit_after_final = False
        for line in script_lines:
            upper = line.upper()
            if upper.startswith("CONNECT "):
                safe_write(f"{line}\n")
            elif upper == "EXIT_AFTER_FINAL":
                exit_after_final = True
            elif upper == "EXIT":
                safe_write("EXIT\n")
            elif upper.startswith("SLEEP "):
                try:
                    seconds = float(line.split(maxsplit=1)[1])
                except Exception:
                    seconds = 0.1
                time.sleep(max(0.0, seconds))
            else:
                safe_write(f"{line}\n")

        client_stderr_lines: list[str] = []
        server_stderr_lines: list[str] = []

        def read_stderr(stderr_pipe, lines_list):
            try:
                for line in iter(stderr_pipe.readline, ''):
                    if line:
                        lines_list.append(line.rstrip())
            except Exception:
                pass

        client_stderr_thread = threading.Thread(
            target=read_stderr,
            args=(self.client.stderr, client_stderr_lines),
            daemon=True,
        )
        client_stderr_thread.start()

        server_stderr_thread = threading.Thread(
            target=read_stderr,
            args=(self.server.stderr, server_stderr_lines),
            daemon=True,
        )
        server_stderr_thread.start()

        output_lines: list[str] = []
        output_complete = threading.Event()
        questions_seen: set[int] = set()
        final_section_started = [False]

        def read_stdout():
            try:
                for line in iter(self.client.stdout.readline, ''):
                    if not line:
                        break
                    output_lines.append(line)
                    stripped = line.strip()
                    if stripped.startswith("Question "):
                        # Extract question number (e.g., "Question 1")
                        parts = stripped.split()
                        question_number = None
                        if len(parts) >= 2:
                            num_part = ''.join(ch for ch in parts[1] if ch.isdigit())
                            if num_part.isdigit():
                                question_number = int(num_part)
                        if question_number is None:
                            question_number = len(questions_seen) + 1
                        if question_number not in questions_seen:
                            questions_seen.add(question_number)
                            answer = str(rng.randint(0, 256))
                            safe_write(f"{answer}\n")
                    if stripped.startswith("Final standings:"):
                        final_section_started[0] = True
                    elif final_section_started[0] and (
                        stripped.startswith("The winner")
                        or stripped.startswith("The winners")
                    ):
                        output_complete.set()
                        break
            except Exception:
                pass
            finally:
                output_complete.set()

        stdout_thread = threading.Thread(target=read_stdout, daemon=True)
        stdout_thread.start()

        deadline = time.time() + 60
        while time.time() < deadline and not output_complete.is_set():
            time.sleep(0.1)
            if self.client.poll() is not None or self.server.poll() is not None:
                break

        stdout_thread.join(timeout=0.5)
        output_complete.set()

        # Gracefully exit the client
        if exit_after_final:
            safe_write("EXIT\n")

        output = "".join(output_lines)

        # Write actual log
        self.client_you_random_actual.write_text(output)

        if self.client_you_random_expected.exists():
            expected_checks = [line.strip() for line in self.client_you_random_expected.read_text().splitlines() if line.strip()]
            for check in expected_checks:
                self.assertIn(check, output, f"Expected substring '{check}' not found in you-mode output")
        else:
            self.client_you_random_expected.write_text("Game starts\nQuestion 1\nFinal standings:\nplayer1 - you")
            self.fail("Expected file for you-mode random test did not exist. Created default checks; please verify and rerun.")

        self.assertIn("Game starts", output, "Should receive READY message in you-mode game")
        self.assertIn("Question 1", output, "Should receive at least the first question in you-mode game")
        self.assertIn("Final standings:", output, "You-mode client should receive final standings")
        self.assertIn("player1 - you", output, "Final standings should list the you-mode player")

        if client_stderr_lines:
            self.fail(f"You-mode client stderr not empty: {'; '.join(client_stderr_lines)}")
        if server_stderr_lines:
            self.fail(f"Server stderr during you-mode test not empty: {'; '.join(server_stderr_lines)}")


class TestScriptedClientSessions(unittest.TestCase):
    """Replay scripted client sessions defined by .in/.expected/.actual files."""
    
    @classmethod
    def setUpClass(cls):
        print("\n\n=== SCRIPTED CLIENT SESSIONS ===\n" + "="*35)
        cls.submission_dir = Path(__file__).resolve().parents[1]
        cls.client_path = cls.submission_dir / "client.py"
        cls.server_path = cls.submission_dir / "server.py"
        cls.tests_dir = Path(__file__).resolve().parent
        cls.server_cfg = cls.tests_dir / "server_config.json"
        cls.client_auto_cfg = cls.tests_dir / "client_auto_config.json"
    
    def setUp(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        self.server = None
        self.client = None
        self._in_file_handle = None
    
    def tearDown(self):
        # Close input file handle if opened
        if self._in_file_handle:
            try:
                self._in_file_handle.close()
            except Exception:
                pass
            self._in_file_handle = None
        
        if self.client and self.client.poll() is None:
            try:
                self.client.terminate()
                self.client.wait(timeout=2)
            except Exception:
                try:
                    self.client.kill()
                except Exception:
                    pass
        # Close client stdio pipes
        if self.client:
            for pipe in (self.client.stdout, self.client.stderr):
                try:
                    if pipe:
                        pipe.close()
                except Exception:
                    pass

        if self.server and self.server.poll() is None:
            try:
                self.server.terminate()
                self.server.wait(timeout=2)
            except Exception:
                try:
                    self.server.kill()
                except Exception:
                    pass
        # Close server stdio pipes
        if self.server:
            for pipe in (self.server.stdout, self.server.stderr):
                try:
                    if pipe:
                        pipe.close()
                except Exception:
                    pass
    
    def _run_client_test_from_files(self, test_name: str):
        """Run a scripted scenario using .in/.expected/.actual artefacts."""
        test_dir = self.tests_dir
        in_file = test_dir / f"{test_name}.in"
        expected_file = test_dir / f"{test_name}.expected"
        actual_file = test_dir / f"{test_name}.actual"
        config_override = test_dir / f"{test_name}.config"
        
        if not in_file.exists():
            self.fail(f"Input file {in_file.name} not found for test '{test_name}'.")
        
        client_config_path = self.client_auto_cfg
        if config_override.exists():
            override_value = config_override.read_text(encoding="utf-8").strip()
            if not override_value:
                self.fail(f"Config override file {config_override.name} is empty for test '{test_name}'.")

            override_path = Path(override_value)
            if not override_path.is_absolute():
                override_path = test_dir / override_path

            if not override_path.exists():
                self.fail(f"Override config {override_path.name} not found for test '{test_name}'.")

            client_config_path = override_path

        # Start server
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        self.server = subprocess.Popen(
            [sys.executable, str(self.server_path), "--config", str(self.server_cfg)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(self.submission_dir),
            env=env,
        )
        time.sleep(0.5)  # Give server time to bind
        
        # Start client with input from .in file
        # Need to keep file open, so open it without context manager
        self._in_file_handle = open(in_file, 'r')
        self.client = subprocess.Popen(
            [sys.executable, str(self.client_path), "--config", str(client_config_path)],
            stdin=self._in_file_handle,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(self.submission_dir),
            env=env,
        )
        
        # Collect output with timeout
        deadline = time.time() + 60
        output_lines = []
        output_complete = threading.Event()
        
        def read_output():
            try:
                for line in iter(self.client.stdout.readline, ''):
                    if line:
                        output_lines.append(line)
                        if "Final standings:" in line:
                            # Read a bit more
                            try:
                                extra = self.client.stdout.read(200)
                                if extra:
                                    output_lines.append(extra)
                            except Exception:
                                pass
                            output_complete.set()
                            break
            except Exception:
                pass
            finally:
                output_complete.set()
        
        reader_thread = threading.Thread(target=read_output, daemon=True)
        reader_thread.start()
        
        # Wait for completion or timeout
        while time.time() < deadline and not output_complete.is_set():
            if self.client.poll() is not None or self.server.poll() is not None:
                break
            time.sleep(0.1)
        
        reader_thread.join(timeout=0.5)
        
        # Write actual output
        actual_output = "".join(output_lines)
        actual_file.write_text(actual_output)
        
        # Compare with expected if it exists
        if expected_file.exists():
            expected_output = expected_file.read_text()
            # Treat each non-empty line in expected as a required substring
            expected_checks = [line for line in expected_output.splitlines() if line.strip()]
            for check in expected_checks:
                self.assertIn(check, actual_output, f"Expected substring not found: {check}")
        else:
            # First run - create expected file from actual
            expected_file.write_text(actual_output)
            self.fail(f"Expected file {expected_file.name} did not exist. Created it from actual output. Please review and run test again.")
        
        # Ensure clean client stderr if process already exited (avoid blocking)
        if self.client and self.client.poll() is not None and self.client.stderr:
            try:
                client_err = self.client.stderr.read()
            except Exception:
                client_err = ""
            # Ignore EOFError caused by stdin reaching end of .in file
            sanitized_err = client_err or ""
            if "EOFError: EOF when reading a line" in sanitized_err:
                sanitized_err = ""
            self.assertFalse(sanitized_err.strip(), f"Scripted client emitted stderr: {client_err}")


class TestPlaceholderSubstitution(unittest.TestCase):
    """Unit tests for placeholder substitution helpers in client and server."""

    @classmethod
    def setUpClass(cls):
        print("\n\n=== PLACEHOLDER SUBSTITUTION ===\n" + "="*35)
        super().setUpClass()

    def test_client_substitute_placeholders_handles_nested_structures(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        base_config = {
            "username": "alice",
            "score": 42,
            "greeting": "Hello {username}",
            "nested": {
                "farewell": "Bye {username}",
                "summary": "Score: {score}"
            },
            "messages": [
                "Welcome {username}",
                "Points: {score}"
            ]
        }

        substituted = submission_client.substitute_placeholders(copy.deepcopy(base_config))

        self.assertEqual(substituted["greeting"], "Hello alice")
        self.assertEqual(substituted["nested"]["farewell"], "Bye alice")
        self.assertEqual(substituted["nested"]["summary"], "Score: 42")
        self.assertEqual(substituted["messages"][0], "Welcome alice")
        self.assertEqual(substituted["messages"][1], "Points: 42")

    def test_server_substitute_placeholders_preserves_runtime_tokens(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        base_config = {
            "points_noun_singular": "point",
            "points_noun_plural": "points",
            "final_standings_heading": "Final standings:",
            "one_winner": "Winner: {}",
            "multiple_winners": "Winners: {}",
            "messages": {
                "ready": "Game in {question_interval_seconds} seconds",
                "feedback": "Correct answer was {correct_answer}",
                "repeat": "Your answer was {answer}"
            },
            "question_interval_seconds": 5
        }

        substituted = submission_server.substitute_placeholders(copy.deepcopy(base_config))

        self.assertEqual(
            substituted["messages"]["ready"],
            "Game in 5 seconds"
        )
        self.assertEqual(
            substituted["messages"]["feedback"],
            "Correct answer was {correct_answer}"
        )
        self.assertEqual(
            substituted["messages"]["repeat"],
            "Your answer was {answer}"
        )


class TestServerGameStateHelpers(unittest.TestCase):
    """Validate leaderboard and final standings formatting logic."""

    @classmethod
    def setUpClass(cls):
        print("\n\n=== SERVER GAME STATE HELPERS ===\n" + "="*35)
        super().setUpClass()

    def setUp(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        self._orig_config = copy.deepcopy(submission_server.CONFIG)
        self._orig_connected = submission_server.connected_players.copy()

        submission_server.CONFIG = {
            "points_noun_singular": "pt",
            "points_noun_plural": "pts",
            "final_standings_heading": "Final standings:",
            "one_winner": "Winner: {}",
            "multiple_winners": "Winners: {}"
        }

    def tearDown(self):
        submission_server.CONFIG = self._orig_config
        submission_server.connected_players = self._orig_connected

    def test_leaderboard_handles_ties_and_pluralisation(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        submission_server.connected_players = {
            object(): {"username": "Alice", "score": 3, "connected": True},
            object(): {"username": "Bob", "score": 3, "connected": True},
            object(): {"username": "Charlie", "score": 1, "connected": False},
        }

        leaderboard = submission_server.generate_leaderboard_state()

        self.assertEqual(
            leaderboard.splitlines(),
            [
                "1. Alice: 3 pts",
                "1. Bob: 3 pts",
                "3. Charlie: 1 pt",
            ],
        )

    def test_final_standings_lists_all_winners(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        submission_server.connected_players = {
            object(): {"username": "Zoe", "score": 5, "connected": True},
            object(): {"username": "Anna", "score": 5, "connected": True},
            object(): {"username": "Mike", "score": 2, "connected": True},
        }

        final_summary = submission_server.generate_final_standings()

        self.assertEqual(
            final_summary.splitlines(),
            [
                "Final standings:",
                "1. Anna: 5 pts",
                "1. Zoe: 5 pts",
                "3. Mike: 2 pts",
                "Winners: Anna, Zoe",
            ],
        )


class TestQuestionGeneration(unittest.TestCase):
    """Smoke tests for random question generation helpers."""

    @classmethod
    def setUpClass(cls):
        print("\n\n=== RANDOM QUESTION GENERATION ===\n" + "="*35)
        super().setUpClass()

    @classmethod
    def setUpClass(cls):
        print("\n\n=== RANDOM QUESTION GENERATION ===\n" + "="*35)
        super().setUpClass()

    def test_mathematics_question_structure_and_answer(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        state = random.getstate()
        try:
            random.seed(123)
            expression = submission_questions.generate_mathematics_question()
        finally:
            random.setstate(state)

        tokens = expression.split()
        self.assertGreaterEqual(len(tokens), 3)
        self.assertEqual(len(tokens) % 2, 1)

        manual_total = int(tokens[0])
        self.assertGreaterEqual(manual_total, 1)
        self.assertLessEqual(manual_total, 100)

        for i in range(1, len(tokens), 2):
            operator = tokens[i]
            operand = int(tokens[i + 1])
            self.assertIn(operator, {"+", "-"})
            self.assertGreaterEqual(operand, 1)
            self.assertLessEqual(operand, 100)
            if operator == "+":
                manual_total += operand
            else:
                manual_total -= operand

        computed_answer = int(submission_questions.calculate_mathematics_answer(expression))
        self.assertEqual(computed_answer, manual_total)

    def test_roman_question_range(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        state = random.getstate()
        try:
            random.seed(321)
            roman_value = submission_questions.generate_roman_numerals_question()
        finally:
            random.setstate(state)

        self.assertTrue(roman_value)
        self.assertTrue(set(roman_value) <= set("IVXLCDM"))

        decimal = int(submission_questions.calculate_roman_numerals_answer(roman_value))
        self.assertGreaterEqual(decimal, 1)
        self.assertLessEqual(decimal, 3999)

    def test_subnet_question_and_usable_address_answer(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        state = random.getstate()
        try:
            random.seed(456)
            subnet = submission_questions.generate_usable_addresses_question()
        finally:
            random.setstate(state)

        self.assertRegex(subnet, r"^\d{1,3}(\.\d{1,3}){3}/\d{1,2}$")
        ip_part, cidr_part = subnet.split('/')
        octets = [int(part) for part in ip_part.split('.')]
        self.assertTrue(all(0 <= octet <= 223 for octet in octets))

        cidr = int(cidr_part)
        self.assertGreaterEqual(cidr, 0)
        self.assertLessEqual(cidr, 32)

        usable = int(submission_questions.calculate_usable_ip_addresses_answer(subnet))
        expected = (2 ** (32 - cidr)) - 2
        self.assertEqual(usable, expected)

    def test_network_and_broadcast_answer_alignment(self):
        print(f"\n---- {self.__class__.__name__}.{self._testMethodName} ----")
        state = random.getstate()
        try:
            random.seed(789)
            subnet = submission_questions.generate_network_broadcast_question()
        finally:
            random.setstate(state)

        self.assertRegex(subnet, r"^\d{1,3}(\.\d{1,3}){3}/\d{1,2}$")
        ip_part, cidr_part = subnet.split('/')
        cidr = int(cidr_part)
        octets = [int(part) for part in ip_part.split('.')]
        self.assertTrue(all(0 <= octet <= 223 for octet in octets))

        answer = submission_questions.calculate_network_broadcast_address_answer(subnet)
        self.assertIn(" and ", answer)
        network_str, broadcast_str = answer.split(" and ")

        def ip_to_int(address: str) -> int:
            parts = [int(part) for part in address.split('.')]
            for part in parts:
                self.assertGreaterEqual(part, 0)
                self.assertLessEqual(part, 255)
            return (
                (parts[0] << 24)
                | (parts[1] << 16)
                | (parts[2] << 8)
                | parts[3]
            )

        original_ip = ip_to_int(ip_part)
        network_ip = ip_to_int(network_str)
        broadcast_ip = ip_to_int(broadcast_str)

        mask = (0xFFFFFFFF << (32 - cidr)) & 0xFFFFFFFF if cidr < 32 else 0xFFFFFFFF
        host_mask = (0xFFFFFFFF >> cidr) if cidr < 32 else 0
        expected_network = original_ip & mask
        expected_broadcast = expected_network | host_mask

        self.assertEqual(network_ip, expected_network)
        self.assertEqual(broadcast_ip, expected_broadcast)


class TestAIIntegration(unittest.TestCase):
    """AI mode end-to-end using the local mock Ollama server."""

    @classmethod
    def setUpClass(cls):
        print("\n\n=== AI INTEGRATION (MOCK OLLAMA) ===\n" + "="*35)
        super().setUpClass()

    @classmethod
    def setUpClass(cls):
        cls.submission_dir = Path(__file__).resolve().parents[1]
        cls.server_path = cls.submission_dir / "server.py"
        cls.client_path = cls.submission_dir / "client.py"
        cls.tests_dir = Path(__file__).resolve().parent
        cls.server_cfg = cls.tests_dir / "server_config.json"

    def setUp(self):
        self.server = None
        self.client = None
        self.ollama = None

    def tearDown(self):
        for proc in (self.client, self.server, self.ollama):
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        # Close stdio pipes
        for proc in (self.client, self.server, self.ollama):
            if proc:
                for pipe in (getattr(proc, 'stdin', None), getattr(proc, 'stdout', None), getattr(proc, 'stderr', None)):
                    try:
                        if pipe:
                            pipe.close()
                    except Exception:
                        pass

    def test_ai_mode_end_to_end_with_mock(self):
        import json as _json
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"

        # Start mock Ollama server (serves on port 8000)
        self.ollama = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve().parents[2] / "ollama.py")],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(Path(__file__).resolve().parents[2]),
        )
        time.sleep(0.3)

        # Create a temp AI client config pointing to port 8000
        ai_cfg = {
            "username": "player3 - ai",
            "client_mode": "ai",
            "ollama_config": {"ollama_host": "localhost", "ollama_port": 8000, "ollama_model": "llama3.2"},
        }
        tf = tempfile.NamedTemporaryFile("w", delete=False, suffix=".json")
        _json.dump(ai_cfg, tf)
        tf_path = tf.name
        tf.close()

        try:
            # Start server
            self.server = subprocess.Popen(
                [sys.executable, str(self.server_path), "--config", str(self.server_cfg)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=str(self.submission_dir),
                env=env,
            )
            time.sleep(0.5)

            # Start AI client
            self.client = subprocess.Popen(
                [sys.executable, str(self.client_path), "--config", tf_path],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=str(self.submission_dir),
                env=env,
            )

            # Connect and wait for final
            self.client.stdin.write("CONNECT localhost:7777\n")
            self.client.stdin.flush()

            output_lines = []
            deadline = time.time() + 60
            while time.time() < deadline:
                line = self.client.stdout.readline()
                if not line:
                    if self.client.poll() is not None:
                        break
                    time.sleep(0.05)
                    continue
                output_lines.append(line)
                if "Final standings:" in line:
                    break

            output = "".join(output_lines)
            self.assertIn("Game starts", output)
            self.assertIn("Question 1", output)
            self.assertIn("Final standings:", output)
        finally:
            try:
                os.remove(tf_path)
            except Exception:
                pass


class TestMultiPlayerE2E(unittest.TestCase):
    """Two auto clients end-to-end; verify both reach final standings."""

    @classmethod
    def setUpClass(cls):
        print("\n\n=== MULTI-PLAYER E2E (2 AUTO CLIENTS) ===\n" + "="*35)
        super().setUpClass()

    @classmethod
    def setUpClass(cls):
        cls.submission_dir = Path(__file__).resolve().parents[1]
        cls.server_path = cls.submission_dir / "server.py"
        cls.client_path = cls.submission_dir / "client.py"
        cls.tests_dir = Path(__file__).resolve().parent
        cls.server_cfg = cls.tests_dir / "server_config.json"
        cls.client_auto_cfg = cls.tests_dir / "client_auto_config.json"

    def setUp(self):
        self.server = None
        self.client_a = None
        self.client_b = None
        self._temp_server_cfg_path = None

    def tearDown(self):
        for proc in (self.client_a, self.client_b, self.server):
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        # Close stdio pipes
        for proc in (self.client_a, self.client_b, self.server):
            if proc:
                for pipe in (getattr(proc, 'stdin', None), getattr(proc, 'stdout', None), getattr(proc, 'stderr', None)):
                    try:
                        if pipe:
                            pipe.close()
                    except Exception:
                        pass
        # Clean up temp server cfg
        if self._temp_server_cfg_path:
            try:
                os.remove(self._temp_server_cfg_path)
            except Exception:
                pass

    def test_auto_mode_two_clients_full_game(self):
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"

        # Create a temp server config with 2 players
        import json as _json
        server_cfg = _json.loads(self.server_cfg.read_text())
        server_cfg["players"] = 2
        tf_server = tempfile.NamedTemporaryFile("w", delete=False, suffix=".json")
        _json.dump(server_cfg, tf_server)
        self._temp_server_cfg_path = tf_server.name
        tf_server.close()

        # Create a temp second auto config (different username)
        cfg2 = {
            "username": "player4 - autoB",
            "client_mode": "auto",
            "ollama_config": {"ollama_host": "localhost", "ollama_port": 11434, "ollama_model": "gemma3:4b"},
        }
        tf = tempfile.NamedTemporaryFile("w", delete=False, suffix=".json")
        _json.dump(cfg2, tf)
        tf_path = tf.name
        tf.close()
        try:
            # Start server
            self.server = subprocess.Popen(
                [sys.executable, str(self.server_path), "--config", str(self._temp_server_cfg_path)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=str(self.submission_dir),
                env=env,
            )
            time.sleep(0.5)

            # Start clients
            self.client_a = subprocess.Popen(
                [sys.executable, str(self.client_path), "--config", str(self.client_auto_cfg)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=str(self.submission_dir),
                env=env,
            )
            self.client_b = subprocess.Popen(
                [sys.executable, str(self.client_path), "--config", tf_path],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=str(self.submission_dir),
                env=env,
            )

            for c in (self.client_a, self.client_b):
                c.stdin.write("CONNECT localhost:7777\n")
                c.stdin.flush()

            # Read until both see final standings
            finals_seen = {self.client_a: False, self.client_b: False}
            deadline = time.time() + 60
            while time.time() < deadline and not all(finals_seen.values()):
                for c in (self.client_a, self.client_b):
                    try:
                        line = c.stdout.readline()
                    except Exception:
                        line = ""
                    if line:
                        if "Final standings:" in line:
                            finals_seen[c] = True
                time.sleep(0.05)

            self.assertTrue(all(finals_seen.values()), "Both clients should reach final standings")
        finally:
            try:
                os.remove(tf_path)
            except Exception:
                pass


class TestTimeoutAndDisconnect(unittest.TestCase):
    """Timeout (no answer) and disconnect behaviors."""

    @classmethod
    def setUpClass(cls):
        print("\n\n=== TIMEOUTS AND DISCONNECTS ===\n" + "="*35)
        super().setUpClass()

    @classmethod
    def setUpClass(cls):
        cls.submission_dir = Path(__file__).resolve().parents[1]
        cls.server_path = cls.submission_dir / "server.py"
        cls.client_path = cls.submission_dir / "client.py"
        cls.tests_dir = Path(__file__).resolve().parent
        cls.base_server_cfg = cls.tests_dir / "server_config.json"
        cls.client_you_cfg = cls.tests_dir / "client_you_config.json"

    def setUp(self):
        self.server = None
        self.client = None

    def tearDown(self):
        for proc in (self.client, self.server):
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        # Close stdio pipes
        for proc in (self.client, self.server):
            if proc:
                for pipe in (getattr(proc, 'stdin', None), getattr(proc, 'stdout', None), getattr(proc, 'stderr', None)):
                    try:
                        if pipe:
                            pipe.close()
                    except Exception:
                        pass

    def test_you_mode_no_answer_times_out(self):
        import json as _json
        # Create server config override with very small question_seconds
        cfg = _json.loads(self.base_server_cfg.read_text())
        cfg["question_seconds"] = 0.3
        tf = tempfile.NamedTemporaryFile("w", delete=False, suffix=".json")
        _json.dump(cfg, tf)
        tf_path = tf.name
        tf.close()

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"

        try:
            self.server = subprocess.Popen(
                [sys.executable, str(self.server_path), "--config", tf_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=str(self.submission_dir),
                env=env,
            )
            time.sleep(0.5)

            self.client = subprocess.Popen(
                [sys.executable, str(self.client_path), "--config", str(self.client_you_cfg)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=str(self.submission_dir),
                env=env,
            )

            self.client.stdin.write("CONNECT localhost:7777\n")
            self.client.stdin.flush()

            output_lines = []
            deadline = time.time() + 60
            while time.time() < deadline:
                line = self.client.stdout.readline()
                if not line:
                    if self.client.poll() is not None:
                        break
                    time.sleep(0.05)
                    continue
                output_lines.append(line)
                if "Final standings:" in line:
                    break
            output = "".join(output_lines)
            self.assertIn("Game starts", output)
            self.assertIn("Final standings:", output)
        finally:
            try:
                os.remove(tf_path)
            except Exception:
                pass

    def test_you_mode_disconnect_still_in_standings(self):
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"

        self.server = subprocess.Popen(
            [sys.executable, str(self.server_path), "--config", str(self.base_server_cfg)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(self.submission_dir),
            env=env,
        )
        time.sleep(0.5)

        self.client = subprocess.Popen(
            [sys.executable, str(self.client_path), "--config", str(self.client_you_cfg)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(self.submission_dir),
            env=env,
        )

        self.client.stdin.write("CONNECT localhost:7777\n")
        self.client.stdin.flush()
        time.sleep(0.2)
        self.client.stdin.write("DISCONNECT\n")
        self.client.stdin.flush()
        
        # After disconnect, the server should remain running; client won't receive standings.
        time.sleep(0.5)
        self.assertIsNone(self.server.poll(), "Server should still be running after client disconnect")

        # Cleanly stop client to avoid hanging
        try:
            self.client.stdin.write("EXIT\n")
            self.client.stdin.flush()
        except Exception:
            pass
        try:
            self.client.wait(timeout=2)
        except Exception:
            pass

        # Server should not have errored out
        server_err = ""
        try:
            if self.server and self.server.stderr:
                # Non-blocking attempt: check if any data available by a short sleep then read
                time.sleep(0.1)
                server_err = self.server.stderr.read() or ""
        except Exception:
            server_err = ""
        self.assertFalse(server_err.strip(), f"Server emitted stderr after disconnect: {server_err}")


class TestBindFailure(unittest.TestCase):
    """Server bind failure reporting on occupied port."""

    @classmethod
    def setUpClass(cls):
        print("\n\n=== SERVER BIND FAILURE HANDLING ===\n" + "="*35)
        super().setUpClass()

    def test_server_port_bind_failure_message(self):
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("0.0.0.0", 7777))
            s.listen(1)
            proc = subprocess.Popen(
                [sys.executable, str(SUBMISSION_DIR / "server.py"), "--config", str(Path(__file__).resolve().parent / "server_config.json")],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=str(SUBMISSION_DIR),
            )
            out, err = proc.communicate(timeout=3)
            self.assertIn("server.py: Binding to port", err)
        finally:
            try:
                s.close()
            except Exception:
                pass


class TestConnectionLifecycle(unittest.TestCase):
    """Client EXIT and BYE (via DISCONNECT) lifecycle behaviors."""

    @classmethod
    def setUpClass(cls):
        print("\n\n=== CONNECTION LIFECYCLE (EXIT/BYE) ===\n" + "="*35)
        super().setUpClass()

    @classmethod
    def setUp(cls):
        pass

    @classmethod
    def tearDown(cls):
        pass

    def _start_server(self):
        submission_dir = Path(__file__).resolve().parents[1]
        server_path = submission_dir / "server.py"
        tests_dir = Path(__file__).resolve().parent
        server_cfg = tests_dir / "server_config.json"
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        proc = subprocess.Popen(
            [sys.executable, str(server_path), "--config", str(server_cfg)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(submission_dir),
            env=env,
        )
        return proc

    def _start_client(self, cfg_name: str):
        submission_dir = Path(__file__).resolve().parents[1]
        client_path = submission_dir / "client.py"
        tests_dir = Path(__file__).resolve().parent
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        proc = subprocess.Popen(
            [sys.executable, str(client_path), "--config", str(tests_dir / cfg_name)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(submission_dir),
            env=env,
        )
        return proc

    def test_exit_after_connect_triggers_disconnect(self):
        server = self._start_server()
        time.sleep(0.5)
        client = self._start_client("client_you_config.json")
        try:
            client.stdin.write("CONNECT localhost:7777\n")
            client.stdin.flush()
            time.sleep(0.2)
            client.stdin.write("EXIT\n")
            client.stdin.flush()

            # Observe server stdout for disconnect line
            found = False
            deadline = time.time() + 5
            while time.time() < deadline and not found:
                try:
                    line = server.stdout.readline()
                except Exception:
                    line = ""
                if line:
                    if "disconnected (but stays in game)" in line:
                        found = True
                        break
                else:
                    time.sleep(0.05)
            self.assertTrue(found, "Server did not log disconnect on client EXIT")
        finally:
            for proc in (client, server):
                if proc and proc.poll() is None:
                    try:
                        proc.terminate()
                        proc.wait(timeout=2)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
            for proc in (client, server):
                if proc:
                    for pipe in (getattr(proc, 'stdin', None), getattr(proc, 'stdout', None), getattr(proc, 'stderr', None)):
                        try:
                            if pipe:
                                pipe.close()
                        except Exception:
                            pass

def _discover_client_io_tests() -> list[str]:
    tests_dir = Path(__file__).resolve().parent
    excluded = {"client_you_mode_random"}
    return sorted(
        path.stem
        for path in tests_dir.glob("*.in")
        if path.stem not in excluded
    )


def _add_client_io_test_methods():
    for test_name in _discover_client_io_tests():
        method_name = f"test_client_output_{test_name}"
        if hasattr(TestScriptedClientSessions, method_name):
            continue

        def _generated_test(self, _name=test_name):
            self._run_client_test_from_files(_name)

        _generated_test.__name__ = method_name
        _generated_test.__doc__ = f"Scripted client regression for '{test_name}'."
        setattr(TestScriptedClientSessions, method_name, _generated_test)


_add_client_io_test_methods()


def main():
    unittest.main(verbosity=2, exit=True)

if __name__ == "__main__":
    main()
