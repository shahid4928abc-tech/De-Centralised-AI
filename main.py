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


def main() -> None:
    parser = argparse.ArgumentParser(description="AETHER local-first swarm foundation")
    parser.add_argument("--health", action="store_true", help="Check provider configuration")
    parser.add_argument("--prompt", help="Send a prompt to the selected provider")
    parser.add_argument("--run-objective", help="Run a complete multi-agent swarm objective")
    parser.add_argument("--provider", default="ollama", help="Registered provider name")
    parser.add_argument("--routes", help="JSON file choosing a model per agent")
    parser.add_argument("--create-task", help="Create a task with this title")
    parser.add_argument("--description", default="", help="Task description")
    parser.add_argument("--priority", type=int, default=0, help="Task priority")
    parser.add_argument("--list-tasks", action="store_true", help="List stored tasks")
    parser.add_argument("--show-task", metavar="TASK_ID", help="Show a task with its messages and artifacts")
    parser.add_argument("--assign-task", metavar="TASK_ID", help="Assign a task")
    parser.add_argument("--agent", help="Agent ID for --assign-task")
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
    if args.create_task:
        task = store.create_task(args.create_task, args.description, args.priority)
        print(json.dumps(task, indent=2))
        return

    if args.list_tasks:
        print(json.dumps(store.list_tasks(), indent=2))
        return

    if args.show_task:
        bundle = store.get_task_bundle(args.show_task)
        if bundle is None:
            raise SystemExit(f"Task not found: {args.show_task}")
        print(json.dumps(bundle, indent=2, ensure_ascii=False))
        return

    if args.assign_task:
        if not args.agent:
            parser.error("--assign-task requires --agent")
        task = store.assign_task(args.assign_task, args.agent)
        print(json.dumps(task, indent=2))
        return

    if args.run_objective:
        router = ModelRouter(settings)
        provider_map = {agent_id: args.provider for agent_id in AGENT_ROLES}
        if args.routes:
            try:
                provider_map = load_routes(args.routes, router, args.provider)
            except ConfigError as exc:
                parser.error(str(exc))
        for agent_id, name in provider_map.items():
            print(f"{agent_id} -> {name}", file=sys.stderr)
        coordinator = SwarmCoordinator(
            router=router, store=store, settings=settings,
            provider_by_agent=provider_map
        )
        try:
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
            task_id="cli-001",
            agent_id="NEXUS",
            purpose="interactive",
            prompt=args.prompt,
        )
        response = ModelRouter(settings).generate(request, args.provider)
        if response.status != "success":
            raise SystemExit(f"Provider error: {response.error}")
        print(response.content)
        return

    parser.print_help()


if __name__ == "__main__":
    main()
