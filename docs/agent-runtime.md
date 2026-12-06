# Workspace agent runtime

AETHER now has a bounded tool-calling runtime for assigned tasks. An agent can list and read workspace files, write files, compile Python, run unit tests, or run a Python file when execution is explicitly enabled.

## Create a specialist

Dynamic agents are persistent role profiles. They reuse a configured model provider; creating a specialist does not train or create a new LLM.

    python main.py --create-agent PYTHON_ENGINEER --agent-title "Python Engineer" --agent-mission "Implement and test Python project changes." --agent-instructions "Inspect before editing. Keep changes small and test them." --agent-provider ollama --agent-capabilities workspace.read,workspace.write,workspace.execute
    python main.py --list-agents

Supported permissions are **workspace.read**, **workspace.write**, and **workspace.execute**. Only grant the permissions needed by the specialist. Enabled dynamic specialists are included in the scheduler's worker pool and use their saved provider and permission profile.

## Run a workspace task

    python main.py --create-task "Create a small Python utility" --description "Create a calculator module and unit tests in the workspace."
    python main.py --assign-task TASK_ID --agent PYTHON_ENGINEER
    python main.py --workspace-task TASK_ID --agent PYTHON_ENGINEER
    python main.py --show-task TASK_ID

The default workspace is **./workspace**; set **AETHER_WORKSPACE_DIR** to change it. The agent has a bounded number of tool steps and calls. File paths are relative to the workspace, parent traversal and protected paths are rejected, file sizes and output are capped, and subprocesses use argument arrays rather than a shell.

Code execution is disabled by default. The operator must explicitly add **--allow-workspace-execution** to **--workspace-task** or **--schedule** to permit Python scripts and tests.

To run all scheduled built-in workers through workspace tools (dynamic specialists always use their workspace profile):

    python main.py --schedule --workspace-mode --allow-workspace-execution

## OS sandbox

On the configured Windows development machine, the runtime uses **Ubuntu on WSL2 + bubblewrap (bwrap)**. Code execution requires both the CLI approval flag and **AETHER_SANDBOX_BACKEND=wsl-bwrap**.

The sandbox:
- Creates isolated user, PID, IPC, UTS, and network namespaces.
- Runs the process as UID/GID 65534 inside the namespace.
- Exposes the Python runtime and system libraries read-only.
- Mounts only the selected workspace as writable.
- Does not mount the Windows host filesystem, project repository, user profile, or credentials.
- Has no network namespace access.
- Uses a bounded execution timeout and capped output.

The Windows host invokes WSL as root only to start bubblewrap; the executed Python process is dropped to the unprivileged namespace identity. Keep the WSL distribution and bubblewrap updated. The sandbox is a Linux namespace boundary, not a separate VM, and should still be treated as defence-in-depth rather than a guarantee against every kernel or WSL vulnerability.

On another machine, leave the backend set to **none** until its OS sandbox is installed and verified. Execution fails closed when no supported backend is configured.

## Run ChatGPT-generated code without using the local LLM

Because the current Qwen model is behind the quality gate, you can still use ChatGPT manually and execute its code through AETHER's sandbox. Put the files ChatGPT produced inside the workspace, then run:

    python main.py --sandbox-compile . --allow-workspace-execution
    python main.py --sandbox-tests --sandbox-test-path tests --allow-workspace-execution
    python main.py --sandbox-run main.py --allow-workspace-execution

Use **--sandbox-test-framework pytest** when the project uses pytest. These direct sandbox commands do not call an LLM; they only compile, test, or run the files you explicitly selected.

A passing SENTINEL response is a model review, not proof that code is correct. Inspect the tool log and test output before approving completion.
