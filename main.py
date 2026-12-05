"""Minimal entry point for checking the local AETHER provider setup."""
import argparse

from aether.core.model_router import ModelRouter
from aether.providers.base import ModelRequest


def main() -> None:
    parser = argparse.ArgumentParser(description="AETHER local-first swarm foundation")
    parser.add_argument("--health", action="store_true", help="Check provider health")
    parser.add_argument("--prompt", help="Send a prompt to the selected provider")
    parser.add_argument("--provider", default="ollama", help="Registered provider name")
    args = parser.parse_args()

    router = ModelRouter()
    if args.health:
        for name, available in router.health().items():
            print(f"{name}: {'available' if available else 'unavailable'}")
        return

    if args.prompt:
        request = ModelRequest(
            task_id="cli-001",
            agent_id="NEXUS",
            purpose="interactive",
            prompt=args.prompt,
        )
        response = router.generate(request, args.provider)
        if response.status != "success":
            raise SystemExit(f"Provider error: {response.error}")
        print(response.content)
        return

    parser.print_help()


if __name__ == "__main__":
    main()
