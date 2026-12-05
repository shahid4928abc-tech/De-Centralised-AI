import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from aether.core.agent_runtime import WorkspaceAgent
from aether.core.workspace import WorkspaceError, WorkspaceTools
from aether.memory.task_store import TaskStore


def local_test_runner(command, root, env, timeout):
    return subprocess.run(
        command, cwd=root, env=env, shell=False,
        capture_output=True, text=True, timeout=timeout, errors="replace",
    )


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "workspace"
        self.tools = WorkspaceTools(
            str(self.root), allow_execution=False, test_runner=local_test_runner
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_read_write_and_listing_stay_in_workspace(self):
        self.tools.write_file("src/app.py", "print('ok')\n")
        self.assertEqual(self.tools.read_file("src/app.py")["content"], "print('ok')\n")
        self.assertEqual(self.tools.list_files("src")["entries"][0]["name"], "app.py")

    def test_parent_traversal_and_absolute_paths_are_rejected(self):
        for path in ("../outside.txt", str(Path(self.temp.name) / "outside.txt")):
            with self.assertRaises(WorkspaceError):
                self.tools.read_file(path)

    def test_secret_and_git_paths_are_blocked(self):
        for path in (".env", ".git/config", "folder/.venv/secret"):
            with self.assertRaises(WorkspaceError):
                self.tools.write_file(path, "no")

    def test_execution_requires_explicit_enablement(self):
        self.tools.write_file("hello.py", "print('hello')\n")
        with self.assertRaisesRegex(WorkspaceError, "execution is disabled"):
            self.tools.run_python("hello.py")

    def test_python_script_runs_when_enabled(self):
        enabled = WorkspaceTools(
            str(self.root), allow_execution=True, test_runner=local_test_runner
        )
        enabled.write_file("hello.py", "print('hello')\n")
        result = enabled.run_python("hello.py")
        self.assertEqual(result["returncode"], 0)
        self.assertIn("hello", result["stdout"])

    def test_tool_permissions_are_enforced(self):
        with self.assertRaisesRegex(WorkspaceError, "lacks permission"):
            self.tools.call("write_file", {"path": "x.txt", "content": "x"}, {"workspace.read"})

    def test_dynamic_agent_profiles_are_persisted_and_validated(self):
        store = TaskStore(str(Path(self.temp.name) / "tasks.db"))
        profile = store.register_agent(
            "PYTHON_SPECIALIST", "Python Specialist", "Build Python tools.",
            "Inspect requirements, write code, and test it.",
            capabilities=["workspace.read", "workspace.write"],
        )
        self.assertEqual(profile["agent_id"], "PYTHON_SPECIALIST")
        self.assertEqual(profile["capabilities"], ["workspace.read", "workspace.write"])
        self.assertTrue(store.get_agent_profile("PYTHON_SPECIALIST")["enabled"])
        with self.assertRaises(ValueError):
            store.register_agent("FORGE", "Override", "x", "y")
        with self.assertRaises(ValueError):
            store.register_agent("BAD", "Bad", "x", "y", capabilities=["shell.root"])


class WorkspaceAgentTests(unittest.TestCase):
    def test_agent_can_use_tools_then_return_final_report(self):
        with tempfile.TemporaryDirectory() as temp:
            tools = WorkspaceTools(temp, allow_execution=False)
            responses = iter([
                json.dumps({
                    "tool_calls": [{
                        "tool": "write_file",
                        "arguments": {"path": "notes.txt", "content": "AETHER workspace ready"}
                    }],
                    "final": "",
                }),
                json.dumps({"tool_calls": [], "final": "Created notes.txt successfully."}),
            ])
            agent = WorkspaceAgent(
                tools, lambda *args: next(responses),
                {"workspace.read", "workspace.write"},
            )
            result = agent.run(
                "task-1", "Create a short note.", "WRITER",
                "Create project files.", "Use the workspace safely.",
            )
            self.assertEqual(result["status"], "REVIEW")
            self.assertEqual(result["steps"], 2)
            self.assertEqual(tools.read_file("notes.txt")["content"], "AETHER workspace ready")
            self.assertEqual(len(result["tool_calls"]), 1)

    def test_agent_tool_call_is_limited_by_capability(self):
        with tempfile.TemporaryDirectory() as temp:
            tools = WorkspaceTools(temp)
            responses = iter([
                json.dumps({
                    "tool_calls": [{
                        "tool": "write_file",
                        "arguments": {"path": "x.txt", "content": "blocked"}
                    }],
                    "final": "",
                }),
                json.dumps({"tool_calls": [], "final": "I could not write the file."}),
            ])
            agent = WorkspaceAgent(tools, lambda *args: next(responses), {"workspace.read"})
            result = agent.run("t", "write", "READER", "read", "read only")
            self.assertEqual(result["tool_calls"][0]["status"], "error")
            self.assertFalse(Path(temp, "x.txt").exists())


class WorkspaceTestRunnerTests(unittest.TestCase):
    def test_unittest_discovery_runs_only_when_approved(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "tests").mkdir()
            (root / "tests" / "test_ok.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n def test_ok(self): self.assertEqual(2 + 2, 4)\n",
                encoding="utf-8",
            )
            runner = WorkspaceTools(
                temp, allow_execution=True, test_runner=local_test_runner
            )
            result = runner.run_tests("unittest", "tests")
            self.assertEqual(result["returncode"], 0, result["stderr"])
            self.assertIn("OK", result["stderr"])


class DynamicWorkspaceCoordinatorTests(unittest.TestCase):
    def test_custom_agent_runs_workspace_and_sentinel_reviews(self):
        from aether.core.config import Settings
        from aether.core.coordinator import SwarmCoordinator
        from aether.providers.base import ModelResponse

        class Router:
            def __init__(self):
                self.steps = iter([
                    json.dumps({
                        "tool_calls": [{
                            "tool": "write_file",
                            "arguments": {"path": "generated.txt", "content": "Created by specialist"}
                        }],
                        "final": "",
                    }),
                    json.dumps({"tool_calls": [], "final": "Created and checked generated.txt."}),
                ])

            def generate(self, request, provider_name="ollama"):
                if request.agent_id == "SENTINEL":
                    content = "VERDICT: PASS\nThe result is present in the workspace."
                elif request.purpose == "workspace_agent_step":
                    content = next(self.steps)
                else:
                    content = "Unexpected call."
                return ModelResponse(
                    request.task_id, provider_name, "fake", content
                )

        with tempfile.TemporaryDirectory() as temp:
            store = TaskStore(str(Path(temp) / "tasks.db"))
            store.register_agent(
                "DOC_WRITER", "Documentation Writer",
                "Create clear project documentation.",
                "Inspect and write files only within the workspace.",
                capabilities=["workspace.read", "workspace.write"],
            )
            task = store.create_task("Create a note", "Create generated.txt.")
            store.assign_task(task["task_id"], "DOC_WRITER")
            settings = Settings(
                data_dir=str(Path(temp) / "data"),
                workspace_dir=str(Path(temp) / "workspace"),
                max_retries=0,
            )
            coordinator = SwarmCoordinator(Router(), store, settings)
            result = coordinator.execute_workspace_task(
                task["task_id"], "DOC_WRITER", allow_execution=False
            )
            self.assertEqual(result["status"], "REVIEW")
            review = coordinator.review_assigned_task(task["task_id"])
            self.assertEqual(review["status"], "REVIEW_APPROVED")
            self.assertEqual(
                (Path(temp) / "workspace" / "generated.txt").read_text(encoding="utf-8"),
                "Created by specialist",
            )
            self.assertEqual(store.get_task(task["task_id"])["status"], "REVIEW_APPROVED")


    def test_execution_fails_closed_without_an_os_sandbox(self):
        with tempfile.TemporaryDirectory() as temp:
            tools = WorkspaceTools(temp, allow_execution=True)
            tools.write_file("hello.py", "print('hello')\n")
            with self.assertRaisesRegex(WorkspaceError, "OS sandbox is not configured"):
                tools.run_python("hello.py")

    @unittest.skipUnless(sys.platform == "win32", "WSL integration test runs on Windows.")
    def test_wsl_bubblewrap_executes_in_isolated_workspace(self):
        import shutil
        if shutil.which("wsl.exe") is None:
            self.skipTest("WSL is not installed.")
        with tempfile.TemporaryDirectory() as temp:
            tools = WorkspaceTools(
                temp, allow_execution=True, sandbox_backend="wsl-bwrap",
                wsl_distro="Ubuntu", wsl_user="root",
            )
            tools.write_file(
                "sandbox_test.py",
                "from pathlib import Path\n"
                "import socket\n"
                "assert not Path('/mnt').exists()\n"
                "try:\n"
                "    socket.create_connection(('1.1.1.1', 53), timeout=1)\n"
                "    print('NETWORK_AVAILABLE')\n"
                "except OSError:\n"
                "    print('NETWORK_BLOCKED')\n"
                "Path('sandbox-output.txt').write_text('isolated', encoding='utf-8')\n"
                "print('WSL_BWRAP_OK')\n",
            )
            result = tools.run_python("sandbox_test.py")
            self.assertEqual(result["returncode"], 0, result["stderr"])
            self.assertIn("WSL_BWRAP_OK", result["stdout"])
            self.assertIn("NETWORK_BLOCKED", result["stdout"])
            self.assertNotIn("NETWORK_AVAILABLE", result["stdout"])
            self.assertEqual(tools.read_file("sandbox-output.txt")["content"], "isolated")


    @unittest.skipUnless(sys.platform == "win32", "WSL integration test runs on Windows.")
    def test_dynamic_agent_writes_and_runs_code_inside_wsl_sandbox(self):
        import shutil
        if shutil.which("wsl.exe") is None:
            self.skipTest("WSL is not installed.")
        from aether.core.config import Settings
        from aether.core.coordinator import SwarmCoordinator
        from aether.providers.base import ModelResponse

        class Router:
            def __init__(self):
                self.steps = iter([
                    json.dumps({"tool_calls": [{
                        "tool": "write_file",
                        "arguments": {
                            "path": "answer.py",
                            "content": "print(6 * 7)\n",
                        },
                    }], "final": ""}),
                    json.dumps({"tool_calls": [{
                        "tool": "run_python",
                        "arguments": {"path": "answer.py", "timeout": 20},
                    }], "final": ""}),
                    json.dumps({"tool_calls": [], "final": "Executed answer.py in the isolated workspace; output was 42."}),
                ])

            def generate(self, request, provider_name="ollama"):
                if request.agent_id == "SENTINEL":
                    content = "VERDICT: PASS\nThe Python output is recorded in the tool log."
                else:
                    content = next(self.steps)
                return ModelResponse(request.task_id, provider_name, "fake", content)

        with tempfile.TemporaryDirectory() as temp:
            store = TaskStore(str(Path(temp) / "tasks.db"))
            store.register_agent(
                "PYTHON_BUILDER", "Python Builder",
                "Create and run small Python utilities.",
                "Use workspace files and run code only through the sandbox.",
                capabilities=["workspace.read", "workspace.write", "workspace.execute"],
            )
            task = store.create_task("Run a Python calculation", "Create answer.py and run it.")
            store.assign_task(task["task_id"], "PYTHON_BUILDER")
            settings = Settings(
                data_dir=str(Path(temp) / "data"),
                workspace_dir=str(Path(temp) / "workspace"),
                sandbox_backend="wsl-bwrap",
                wsl_distro="Ubuntu",
                wsl_user="root",
                max_retries=0,
            )
            coordinator = SwarmCoordinator(Router(), store, settings)
            result = coordinator.execute_workspace_task(
                task["task_id"], "PYTHON_BUILDER", allow_execution=True
            )
            self.assertEqual(result["status"], "REVIEW")
            self.assertIn("42", result["tool_calls"][1]["result"]["stdout"])
            review = coordinator.review_assigned_task(task["task_id"])
            self.assertEqual(review["status"], "REVIEW_APPROVED")


    def test_scheduler_can_assign_work_to_a_dynamic_specialist(self):
        from aether.core.config import Settings
        from aether.core.coordinator import SwarmCoordinator
        from aether.providers.base import ModelResponse

        class Router:
            def generate(self, request, provider_name="ollama"):
                if request.agent_id == "SENTINEL":
                    content = "VERDICT: PASS\nThe task output is acceptable."
                elif request.agent_id == "DOC_WRITER" and request.purpose == "workspace_agent_step":
                    content = json.dumps({
                        "tool_calls": [],
                        "final": "Dynamic documentation specialist completed its task.",
                    })
                else:
                    content = json.dumps({
                        "findings": "Built-in worker completed its task.",
                        "assumptions": "",
                        "limitations": "",
                        "help_request": None,
                    })
                return ModelResponse(request.task_id, provider_name, "fake", content)

        with tempfile.TemporaryDirectory() as temp:
            store = TaskStore(str(Path(temp) / "tasks.db"))
            store.register_agent(
                "DOC_WRITER", "Documentation Writer",
                "Create project documentation.",
                "Use workspace tools and report what was produced.",
                capabilities=["workspace.read", "workspace.write"],
            )
            store.create_task("First task", "Handle the first task.")
            store.create_task("Second task", "Handle the second task.")
            settings = Settings(
                data_dir=str(Path(temp) / "data"),
                workspace_dir=str(Path(temp) / "workspace"),
                max_concurrent_tasks=2,
                max_retries=0,
            )
            coordinator = SwarmCoordinator(Router(), store, settings)
            result = coordinator.run_scheduler(max_tasks=2)
            agents = {item["agent"] for item in result["results"]}
            self.assertIn("DOC_WRITER", agents)
            self.assertEqual(len(result["results"]), 2)
            self.assertTrue(all(item["status"] == "REVIEW_APPROVED" for item in result["results"]))


if __name__ == "__main__":
    unittest.main()
