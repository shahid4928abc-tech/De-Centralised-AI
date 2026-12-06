"""Command-line entry point for the AETHER local-first foundation."""
import argparse
import json
import os
import sys

from aether.core.config import ConfigError, Settings, load_env_file
from aether.core.model_router import ModelRouter
from aether.core.routes import load_routes
from aether.core.coordinator import SwarmCoordinator
from aether.agents.roles import AGENT_ROLES
from aether.memory.task_store import TaskStore
from aether.providers.base import ModelRequest
from aether.providers.manual_import import ManualImportProvider
from aether.evaluation.benchmark import run_benchmark
from aether.distributed.worker import WorkerNode
from aether.distributed.client import RemoteWorkerClient
from aether.core.workspace import WorkspaceTools


def routed_coordinator(settings, store, provider, routes_file):
    router = ModelRouter(settings)
    provider_map = {agent_id: provider for agent_id in AGENT_ROLES}
    if routes_file:
        provider_map = load_routes(routes_file, router, provider)
    for agent_id, name in provider_map.items():
        print(f"{agent_id} -> {name}", file=sys.stderr)
    return SwarmCoordinator(
        router=router, store=store, settings=settings,
        provider_by_agent=provider_map,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="AETHER local-first swarm foundation")
    parser.add_argument("--health", action="store_true", help="Check provider configuration")
    parser.add_argument("--prompt", help="Send a prompt to the selected provider")
    parser.add_argument("--run-objective", help="Run a complete multi-agent swarm objective")
    parser.add_argument("--discover-work", help="Ask agents to propose useful follow-up tasks")
    parser.add_argument("--schedule", action="store_true", help="Dispatch dependency-ready pending tasks")
    parser.add_argument("--max-tasks", type=int, default=20, help="Maximum tasks dispatched by one scheduler run")
    parser.add_argument("--provider", default="ollama", help="Registered provider name")
    parser.add_argument("--routes", help="JSON file choosing a model per agent")
    parser.add_argument("--create-task", help="Create a task with this title")
    parser.add_argument("--description", default="", help="Task description")
    parser.add_argument("--priority", type=int, default=0, help="Task priority")
    parser.add_argument("--add-dependency", metavar="TASK_ID", help="Task that must wait")
    parser.add_argument("--depends-on", metavar="TASK_ID", help="Prerequisite task ID")
    parser.add_argument("--review-task", metavar="TASK_ID", help="Send a worker result to SENTINEL")
    parser.add_argument("--approve-task", metavar="TASK_ID", help="Approve a reviewed task")
    parser.add_argument("--complete-task", metavar="TASK_ID", help="Mark an approved task complete")
    parser.add_argument("--retry-task", metavar="TASK_ID", help="Return a failed task to PENDING")
    parser.add_argument("--list-tasks", action="store_true", help="List stored tasks")
    parser.add_argument("--show-task", metavar="TASK_ID", help="Show a task with its messages and artifacts")
    parser.add_argument("--assign-task", metavar="TASK_ID", help="Assign a task")
    parser.add_argument("--work-task", metavar="TASK_ID", help="Execute a task assigned to --agent")
    parser.add_argument("--agent", help="Agent ID for task or mailbox operation")
    parser.add_argument("--inbox", metavar="AGENT", help="Show pending messages for an agent")
    parser.add_argument("--claim-message", metavar="MESSAGE_ID", help="Claim a message for --agent")
    parser.add_argument("--complete-message", metavar="MESSAGE_ID", help="Acknowledge a claimed message")
    parser.add_argument("--release-message", metavar="MESSAGE_ID", help="Return a claimed message to its inbox")
    parser.add_argument("--list-proposals", action="store_true", help="List agent-generated work proposals")
    parser.add_argument("--approve-proposal", metavar="PROPOSAL_ID", help="Approve a proposal and create a task")
    parser.add_argument("--reject-proposal", metavar="PROPOSAL_ID", help="Reject a proposal")
    parser.add_argument("--create-agent", metavar="AGENT_ID", help="Create or update a dynamic specialist")
    parser.add_argument("--agent-title", default="", help="Dynamic specialist title")
    parser.add_argument("--agent-mission", default="", help="Dynamic specialist mission")
    parser.add_argument("--agent-instructions", default="", help="Dynamic specialist instructions")
    parser.add_argument("--agent-provider", default="ollama", help="Provider for a dynamic specialist")
    parser.add_argument("--agent-capabilities", default="workspace.read", help="Comma-separated workspace.read,workspace.write,workspace.execute")
    parser.add_argument("--list-agents", action="store_true", help="List built-in and dynamic agents")
    parser.add_argument("--workspace-task", metavar="TASK_ID", help="Execute an assigned task using workspace tools")
    parser.add_argument("--allow-workspace-execution", action="store_true", help="Permit the workspace agent to run Python and tests")
    parser.add_argument("--workspace-mode", action="store_true", help="Run scheduled built-in workers through workspace tools")
    sandbox_group = parser.add_mutually_exclusive_group()
    sandbox_group.add_argument("--sandbox-run", metavar="PATH", help="Run a Python file in the OS sandbox")
    sandbox_group.add_argument("--sandbox-tests", action="store_true", help="Run workspace tests in the OS sandbox")
    sandbox_group.add_argument("--sandbox-compile", nargs="?", const=".", metavar="PATH", help="Compile Python files in the OS sandbox")
    parser.add_argument("--sandbox-test-framework", choices=["unittest", "pytest"], default="unittest")
    parser.add_argument("--sandbox-test-path", default=".", help="Workspace-relative test directory or file")
    parser.add_argument("--serve-worker", action="store_true", help="Start an authenticated remote worker node")
    parser.add_argument("--worker-host", default="127.0.0.1", help="Worker bind address; non-loopback requires TLS")
    parser.add_argument("--worker-port", type=int, default=8766, help="Worker bind port")
    parser.add_argument("--worker-cert", help="TLS certificate for a network worker node")
    parser.add_argument("--worker-key", help="TLS private key for a network worker node")
    parser.add_argument("--dispatch-remote", metavar="URL", help="Send one task to a remote worker node")
    parser.add_argument("--remote-agent", default="FORGE", help="Agent ID registered on the remote node")
    parser.add_argument("--remote-title", default="", help="Remote task title")
    parser.add_argument("--remote-description", default="", help="Remote task description")
    parser.add_argument("--remote-priority", type=int, default=0, help="Remote task priority")
    parser.add_argument("--remote-request-id", help="Stable idempotency key to reuse when retrying a remote dispatch")
    parser.add_argument("--remote-task-status", metavar="TASK_ID", help="Fetch status for a task on --dispatch-remote worker")
    parser.add_argument("--benchmark", action="store_true", help="Run the deterministic model-quality benchmark")
    parser.add_argument("--benchmark-provider", default="ollama", help="Provider to benchmark")
    parser.add_argument("--benchmark-model", help="Specific model override for the provider")
    parser.add_argument("--benchmark-baseline", default="benchmarks/chatgpt_gpt6_baseline.json", help="JSON file containing ChatGPT baseline responses")
    parser.add_argument("--benchmark-output", help="Benchmark report output path (defaults under AETHER_DATA_DIR)")
    parser.add_argument("--import-contribution", metavar="TASK_ID", help="Import a manually generated ChatGPT response into a task")
    parser.add_argument("--contribution-file", help="Text file containing the manual response")
    parser.add_argument("--source-label", default="ChatGPT GPT-6 (manual)", help="Label for the manual contribution source")
    args = parser.parse_args()
    load_env_file()
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        parser.error(str(exc))

    if args.health:
        router = ModelRouter(settings)
        for name, available in router.health().items():
            print(f"{name}: {'configured' if available else 'not configured'}")
        if settings.require_model_benchmark:
            gate_error = router.quality_gate_error("ollama")
            print(
                "ollama quality gate: " + (
                    f"blocked - {gate_error}" if gate_error else "passed"
                )
            )
        print(f"workspace sandbox: {settings.sandbox_backend}")
        return

    store = TaskStore(settings.database_path)
    if args.sandbox_run or args.sandbox_tests or args.sandbox_compile is not None:
        if not args.allow_workspace_execution:
            parser.error("Sandbox execution requires --allow-workspace-execution")
        workspace = WorkspaceTools(
            settings.workspace_dir,
            allow_execution=True,
            sandbox_backend=settings.sandbox_backend,
            wsl_distro=settings.wsl_distro,
            wsl_user=settings.wsl_user,
        )
        try:
            if args.sandbox_run:
                result = workspace.run_python(args.sandbox_run)
            elif args.sandbox_tests:
                result = workspace.run_tests(
                    args.sandbox_test_framework, args.sandbox_test_path
                )
            else:
                result = workspace.compile_python(args.sandbox_compile)
        except Exception as exc:
            raise SystemExit(f"Sandbox operation failed: {exc}") from exc
        print(json.dumps(result, indent=2, ensure_ascii=True))
        if result.get("returncode") != 0:
            raise SystemExit(1)
        return
    if args.benchmark:
        router = ModelRouter(settings)
        if args.routes:
            load_routes(args.routes, router, args.provider)
        baseline = None
        if args.benchmark_baseline and os.path.isfile(args.benchmark_baseline):
            with open(args.benchmark_baseline, "r", encoding="utf-8") as handle:
                baseline = json.load(handle)
            if not isinstance(baseline, dict):
                raise SystemExit("Benchmark baseline must be a JSON object.")
        report = run_benchmark(
            router, args.benchmark_provider, args.benchmark_model, baseline
        )
        output = os.path.abspath(
            args.benchmark_output or os.path.join(settings.data_dir, "benchmarks", "latest.json")
        )
        os.makedirs(os.path.dirname(output), exist_ok=True)
        with open(output, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, ensure_ascii=False)
        print(json.dumps({
            "report": output,
            "candidate_score": report["candidate_score"],
            "total_cases": report["total_cases"],
            "chatgpt_baseline_score": report.get("chatgpt_baseline_score"),
            "recommendation": report["recommendation"],
        }, indent=2))
        return
    if args.import_contribution:
        if not args.contribution_file:
            parser.error("--import-contribution requires --contribution-file")
        task = store.get_task(args.import_contribution)
        if task is None:
            raise SystemExit(f"Task not found: {args.import_contribution}")
        allowed_statuses = {"PENDING", "ASSIGNED", "NEEDS_REVISION", "RUNNING"}
        if task["status"] not in allowed_statuses:
            raise SystemExit(
                "Manual contributions can only be imported into PENDING, ASSIGNED, "
                "NEEDS_REVISION, or RUNNING tasks."
            )
        try:
            with open(args.contribution_file, "r", encoding="utf-8-sig") as handle:
                content = handle.read(200_001)
            if len(content.encode("utf-8")) > 200_000:
                raise ValueError("Manual contribution exceeds the 200 KB limit.")
            if not args.source_label.strip():
                raise ValueError("Source label cannot be empty.")
            request = ModelRequest(
                task_id=args.import_contribution, agent_id="NEXUS",
                purpose="manual_contribution", prompt=task["description"],
            )
            response = ManualImportProvider().import_contribution(
                request, content, args.source_label
            )
            if task["status"] == "PENDING":
                store.assign_task(args.import_contribution, "CHATGPT")
                store.transition(args.import_contribution, "RUNNING")
            elif task["status"] in {"ASSIGNED", "NEEDS_REVISION"}:
                store.transition(args.import_contribution, "RUNNING")
            store.add_artifact(
                args.import_contribution, "manual-contribution.md",
                f"Source: {args.source_label}\n\n{response.content}", "text/markdown",
            )
            store.add_message(
                args.source_label[:80], "NEXUS", "MANUAL_CONTRIBUTION",
                response.content, task_id=args.import_contribution,
            )
            store.transition(
                args.import_contribution, "REVIEW", result=response.content
            )
        except Exception as exc:
            current = store.get_task(args.import_contribution)
            if current and current["status"] == "RUNNING":
                try:
                    store.transition(args.import_contribution, "FAILED", error=str(exc))
                except Exception:
                    pass
            raise SystemExit(f"Contribution import failed: {exc}") from exc
        print(json.dumps(store.get_task(args.import_contribution), indent=2, ensure_ascii=True))
        return
    if args.serve_worker:
        token = os.getenv("AETHER_WORKER_TOKEN", "")
        allow_execution = os.getenv("AETHER_WORKER_ALLOW_EXECUTION", "false").lower() == "true"
        try:
            coordinator = routed_coordinator(settings, store, args.provider, args.routes)
            node = WorkerNode(
                coordinator, token, args.worker_host, args.worker_port,
                allow_execution, args.worker_cert, args.worker_key,
                settings.max_concurrent_tasks,
            )
            print(
                f"AETHER worker listening on {args.worker_host}:{args.worker_port}; "
                f"workspace execution={'enabled' if allow_execution else 'disabled'}",
                flush=True,
            )
            node.serve_forever()
        except Exception as exc:
            raise SystemExit(f"Worker startup failed: {exc}") from exc
        return
    if args.dispatch_remote:
        token = os.getenv("AETHER_WORKER_TOKEN", "")
        if not args.remote_task_status and (
            not args.remote_title.strip() or not args.remote_description.strip()
        ):
            parser.error("--dispatch-remote requires --remote-title and --remote-description unless --remote-task-status is used")
        try:
            client = RemoteWorkerClient(args.dispatch_remote, token)
            if args.remote_task_status:
                result = client.get_task(args.remote_task_status)
            else:
                result = client.submit_task(
                    args.remote_agent, args.remote_title,
                    args.remote_description, args.remote_priority,
                    args.remote_request_id,
                )
            print(json.dumps(result, indent=2, ensure_ascii=False))
        except Exception as exc:
            raise SystemExit(f"Remote dispatch failed: {exc}") from exc
        return
    if args.create_agent:
        capabilities = [item.strip() for item in args.agent_capabilities.split(",") if item.strip()]
        try:
            agent_router = ModelRouter(settings)
            if args.routes:
                load_routes(args.routes, agent_router, args.provider)
            if args.agent_provider not in agent_router.providers:
                raise ValueError(f"Unknown agent provider: {args.agent_provider}")
            profile = store.register_agent(
                args.create_agent, args.agent_title, args.agent_mission,
                args.agent_instructions, args.agent_provider, capabilities,
            )
        except (TypeError, ValueError) as exc:
            raise SystemExit(f"Agent creation failed: {exc}") from exc
        print(json.dumps(profile, indent=2, ensure_ascii=False))
        return
    if args.list_agents:
        builtins = [
            {"agent_id": role.agent_id, "title": role.title, "mission": role.mission,
             "provider": "configured route/default", "capabilities": (
                 ["coordination"] if role.agent_id == "NEXUS"
                 else ["review"] if role.agent_id in {"SENTINEL", "ORACLE"}
                 else ["workspace.read"] if role.agent_id == "ATLAS"
                 else ["workspace.read", "workspace.write", "workspace.execute"]
             ),
             "built_in": True}
            for role in AGENT_ROLES.values()
        ]
        custom = [{**profile, "built_in": False} for profile in store.list_agent_profiles()]
        print(json.dumps(builtins + custom, indent=2, ensure_ascii=False))
        return
    if args.workspace_task:
        if not args.agent:
            parser.error("--workspace-task requires --agent")
        try:
            coordinator = routed_coordinator(settings, store, args.provider, args.routes)
            result = coordinator.execute_workspace_task(
                args.workspace_task, args.agent, args.allow_workspace_execution
            )
            try:
                result["sentinel_review"] = coordinator.review_assigned_task(
                    args.workspace_task
                )
            except Exception as review_exc:
                result["sentinel_review_error"] = str(review_exc)
        except Exception as exc:
            raise SystemExit(f"Workspace task failed: {exc}") from exc
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    if args.add_dependency:
        if not args.depends_on:
            parser.error("--add-dependency requires --depends-on")
        try:
            result = store.add_dependency(args.add_dependency, args.depends_on)
        except (KeyError, ValueError) as exc:
            raise SystemExit(f"Dependency update failed: {exc}") from exc
        print(json.dumps(result, indent=2))
        return
    if args.review_task:
        try:
            coordinator = routed_coordinator(settings, store, args.provider, args.routes)
            result = coordinator.review_assigned_task(args.review_task)
        except Exception as exc:
            raise SystemExit(f"Task review failed: {exc}") from exc
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    if args.approve_task:
        task = store.get_task(args.approve_task)
        if task is None:
            raise SystemExit(f"Task not found: {args.approve_task}")
        print(json.dumps(store.transition(args.approve_task, "REVIEW_APPROVED"), indent=2))
        return
    if args.retry_task:
        try:
            print(json.dumps(store.retry_failed_task(args.retry_task), indent=2))
        except (KeyError, ValueError) as exc:
            raise SystemExit(f"Task retry failed: {exc}") from exc
        return
    if args.complete_task:
        task = store.get_task(args.complete_task)
        if task is None:
            raise SystemExit(f"Task not found: {args.complete_task}")
        if task["status"] != "REVIEW_APPROVED":
            raise SystemExit("Only REVIEW_APPROVED tasks can be completed.")
        print(json.dumps(store.transition(args.complete_task, "COMPLETED"), indent=2))
        return
    if args.schedule:
        try:
            coordinator = routed_coordinator(settings, store, args.provider, args.routes)
            result = coordinator.run_scheduler(
                args.max_tasks, args.allow_workspace_execution, args.workspace_mode
            )
        except Exception as exc:
            raise SystemExit(f"Scheduler failed: {exc}") from exc
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    if args.create_task:
        print(json.dumps(store.create_task(args.create_task, args.description, args.priority), indent=2))
        return
    if args.list_tasks:
        print(json.dumps(store.list_tasks(), indent=2))
        return
    if args.show_task:
        bundle = store.get_task_bundle(args.show_task)
        if bundle is None:
            raise SystemExit(f"Task not found: {args.show_task}")
        bundle["dependencies"] = store.get_task_dependencies(args.show_task)
        print(json.dumps(bundle, indent=2, ensure_ascii=False))
        return
    if args.assign_task:
        if not args.agent:
            parser.error("--assign-task requires --agent")
        print(json.dumps(store.assign_task(args.assign_task, args.agent), indent=2))
        return
    if args.work_task:
        if not args.agent:
            parser.error("--work-task requires --agent")
        try:
            coordinator = routed_coordinator(settings, store, args.provider, args.routes)
            result = coordinator.execute_assigned_task(
                args.work_task, args.agent,
                args.allow_workspace_execution, args.workspace_mode,
            )
            if result.get("status") == "REVIEW":
                try:
                    result["sentinel_review"] = coordinator.review_assigned_task(args.work_task)
                except Exception as review_exc:
                    result["sentinel_review_error"] = str(review_exc)
        except Exception as exc:
            raise SystemExit(f"Task execution failed: {exc}") from exc
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    if args.inbox:
        print(json.dumps(store.get_inbox(args.inbox, include_claimed=True), indent=2))
        return
    if args.claim_message:
        if not args.agent:
            parser.error("--claim-message requires --agent")
        message = store.claim_message(args.claim_message, args.agent)
        if message is None:
            raise SystemExit("Message is unavailable, already claimed, or addressed to another agent.")
        print(json.dumps(message, indent=2))
        return
    if args.complete_message or args.release_message:
        if not args.agent:
            parser.error("Message acknowledgement or release requires --agent")
        if args.complete_message and args.release_message:
            parser.error("Choose either --complete-message or --release-message")
        message_id = args.complete_message or args.release_message
        changed = (
            store.complete_message(message_id, args.agent)
            if args.complete_message
            else store.release_message(message_id, args.agent)
        )
        if not changed:
            raise SystemExit("Message was not changed; check its recipient and status.")
        print("Message acknowledged." if args.complete_message else "Message returned to inbox.")
        return
    if args.list_proposals:
        print(json.dumps(store.list_proposals(), indent=2, ensure_ascii=False))
        return
    if args.approve_proposal:
        print(json.dumps(store.approve_proposal(args.approve_proposal), indent=2))
        return
    if args.reject_proposal:
        print(json.dumps(store.reject_proposal(args.reject_proposal), indent=2))
        return
    if args.discover_work:
        try:
            coordinator = routed_coordinator(settings, store, args.provider, args.routes)
            result = coordinator.discover_work(args.discover_work)
        except Exception as exc:
            raise SystemExit(f"Work discovery failed: {exc}") from exc
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    if args.run_objective:
        try:
            coordinator = routed_coordinator(settings, store, args.provider, args.routes)
            result = coordinator.run(args.run_objective)
        except Exception as exc:
            raise SystemExit(f"Swarm failed: {exc}") from exc
        print(json.dumps({
            "task_id": result["task_id"],
            "status": result["status"],
            "worker_tasks": len(result["workers"]),
            "result": result["result"],
        }, indent=2))
        return
    if args.prompt:
        request = ModelRequest(
            task_id="cli-001", agent_id="NEXUS",
            purpose="interactive", prompt=args.prompt,
        )
        response = ModelRouter(settings).generate(request, args.provider)
        if response.status != "success":
            raise SystemExit(f"Provider error: {response.error}")
        print(response.content)
        return
    parser.print_help()


if __name__ == "__main__":
    main()
