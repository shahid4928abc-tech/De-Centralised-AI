import json
import unittest

from aether.evaluation.benchmark import CASES, run_benchmark, score_case
from aether.providers.base import ModelResponse


BASELINE = {
    "arithmetic": "1901",
    "json_contract": '{"ready":true,"count":3,"items":["alpha","beta"]}',
    "three_bullets": "- A\n- B\n- C",
    "clarification": "Which restaurant, location, party size, and preferred time should I use for tomorrow?",
    "python_function": "def is_even(n):\n    return n % 2 == 0",
    "fact_extraction": "start=12 March 2025\nend=30 April 2025",
}


class FakeRouter:
    def generate(self, request, provider_name="ollama"):
        case_id = request.task_id.replace("benchmark-", "")
        content = BASELINE[case_id]
        return ModelResponse(request.task_id, provider_name, "fake-model", content)


class EvaluationTests(unittest.TestCase):
    def test_chatgpt_baseline_passes_every_deterministic_case(self):
        for case in CASES:
            passed, detail = score_case(case["id"], BASELINE[case["id"]])
            self.assertTrue(passed, f"{case['id']}: {detail}")

    def test_benchmark_compares_candidate_with_chatgpt_baseline(self):
        report = run_benchmark(FakeRouter(), "ollama", "fake-model", BASELINE)
        self.assertEqual(report["candidate_score"], len(CASES))
        self.assertEqual(report["chatgpt_baseline_score"], len(CASES))
        self.assertEqual(
            report["recommendation"], "LOCAL_MODEL_PASSES_THIS_LIMITED_BASELINE"
        )

    def test_missing_baseline_does_not_claim_model_is_better(self):
        report = run_benchmark(FakeRouter(), "ollama", "fake-model")
        self.assertEqual(
            report["recommendation"], "BASELINE_REQUIRED_BEFORE_MODEL_SELECTION"
        )


if __name__ == "__main__":
    unittest.main()


class QualityGateTests(unittest.TestCase):
    def test_local_model_is_blocked_without_a_passing_benchmark(self):
        import tempfile
        from pathlib import Path
        from aether.core.config import Settings
        from aether.core.model_router import ModelRouter
        from aether.providers.base import ModelRequest

        with tempfile.TemporaryDirectory() as temp:
            settings = Settings(
                data_dir=temp,
                require_model_benchmark=True,
            )
            router = ModelRouter(settings)
            request = ModelRequest("t", "NEXUS", "planning", "hello")
            response = router.generate(request, "ollama")
            self.assertEqual(response.status, "error")
            self.assertIn("Local model blocked", response.error)

    def test_quality_gate_requires_exact_model_and_pass_recommendation(self):
        import tempfile
        from pathlib import Path
        from aether.core.config import Settings
        from aether.core.model_router import ModelRouter
        from aether.providers.base import ModelRequest

        with tempfile.TemporaryDirectory() as temp:
            report_dir = Path(temp) / "benchmarks"
            report_dir.mkdir()
            (report_dir / "latest.json").write_text(json.dumps({
                "provider": "ollama",
                "tested_model": "qwen3:4b-instruct-2507-q4_K_M",
                "recommendation": "LOCAL_MODEL_PASSES_THIS_LIMITED_BASELINE",
                "results": [],
            }), encoding="utf-8")
            settings = Settings(data_dir=temp, require_model_benchmark=True)
            router = ModelRouter(settings)

            class StubProvider:
                name = "ollama"
                def generate(self, request):
                    return ModelResponse(
                        request.task_id, "ollama", "qwen3:4b-instruct-2507-q4_K_M", "ok"
                    )
                def health_check(self):
                    from aether.providers.base import ProviderHealth
                    return ProviderHealth("ollama", True)

            router.register(StubProvider())
            response = router.generate(
                ModelRequest("t", "NEXUS", "planning", "hello"), "ollama"
            )
            self.assertEqual(response.status, "success")
            blocked = router.generate(
                ModelRequest("t", "NEXUS", "planning", "hello", model="different-model"),
                "ollama",
            )
            self.assertEqual(blocked.status, "error")
            self.assertIn("did not pass", blocked.error)


class SchedulerQualityGateTests(unittest.TestCase):
    def test_scheduler_does_not_assign_tasks_when_local_model_fails_quality_gate(self):
        import tempfile
        from pathlib import Path
        from aether.core.config import Settings
        from aether.core.coordinator import CoordinationError, SwarmCoordinator
        from aether.memory.task_store import TaskStore
        from aether.providers.base import ModelResponse, ProviderHealth

        class Provider:
            def health_check(self):
                return ProviderHealth("ollama", True)

        class Router:
            providers = {"ollama": Provider()}
            def health(self):
                return {"ollama": True}
            def quality_gate_error(self, provider_name, model=None):
                return "local model did not beat ChatGPT baseline"
            def generate(self, request, provider_name="ollama"):
                return ModelResponse(request.task_id, provider_name, "fake", "unused")

        with tempfile.TemporaryDirectory() as temp:
            store = TaskStore(str(Path(temp) / "tasks.db"))
            task = store.create_task("Must remain pending", "No local model use.")
            settings = Settings(
                data_dir=temp, require_model_benchmark=True, max_retries=0
            )
            coordinator = SwarmCoordinator(Router(), store, settings)
            with self.assertRaisesRegex(CoordinationError, "quality gate"):
                coordinator.run_scheduler()
            self.assertEqual(store.get_task(task["task_id"])["status"], "PENDING")
