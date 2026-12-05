"""Command-line entry point for the AETHER local-first foundation."""
import argparse
import json
import sys

from aether.core.config import ConfigError, Settings, load_env_file
from aether.core.model_router import ModelRouter
from aether.core.routes import load_routes
from aether.core.coordinator import SwarmCoordinator
from aether.agents.roles import AGENT_ROLES
from aether.memory.task_store import TaskStore
from aether.providers.base import ModelRequest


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
        return

    store = TaskStore(settings.database_path)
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
            result = coordinator.run_scheduler(args.max_tasks)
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
            result = coordinator.execute_assigned_task(args.work_task, args.agent)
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
