"""Command-line entry point for the AETHER local-first foundation."""
import argparse
import json

from aether.core.model_router import ModelRouter
from aether.memory.task_store import TaskStore
from aether.providers.base import ModelRequest


def main() -> None:
    parser = argparse.ArgumentParser(description="AETHER local-first swarm foundation")
    parser.add_argument("--health", action="store_true", help="Check provider configuration")
    parser.add_argument("--prompt", help="Send a prompt to the selected provider")
    parser.add_argument("--provider", default="ollama", help="Registered provider name")
    parser.add_argument("--create-task", help="Create a task with this title")
    parser.add_argument("--description", default="", help="Task description")
    parser.add_argument("--priority", type=int, default=0, help="Task priority")
    parser.add_argument("--list-tasks", action="store_true", help="List stored tasks")
    parser.add_argument("--assign-task", metavar="TASK_ID", help="Assign a task")
    parser.add_argument("--agent", help="Agent ID for --assign-task")
    args = parser.parse_args()

    if args.health:
        router = ModelRouter()
        for name, available in router.health().items():
            print(f"{name}: {'configured' if available else 'not configured'}")
        return

    store = TaskStore()
    if args.create_task:
        task = store.create_task(args.create_task, args.description, args.priority)
        print(json.dumps(task, indent=2))
        return

    if args.list_tasks:
        print(json.dumps(store.list_tasks(), indent=2))
        return

    if args.assign_task:
        if not args.agent:
            parser.error("--assign-task requires --agent")
        task = store.assign_task(args.assign_task, args.agent)
        print(json.dumps(task, indent=2))
        return

    if args.prompt:
        request = ModelRequest(
            task_id="cli-001",
            agent_id="NEXUS",
            purpose="interactive",
            prompt=args.prompt,
        )
        response = ModelRouter().generate(request, args.provider)
        if response.status != "success":
            raise SystemExit(f"Provider error: {response.error}")
        print(response.content)
        return

    parser.print_help()


if __name__ == "__main__":
    main()
