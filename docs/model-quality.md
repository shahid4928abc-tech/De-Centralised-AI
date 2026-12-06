# Model quality policy

AETHER must not assume that a local model is better because it is cheaper or private. It includes a small deterministic benchmark and a manual ChatGPT contribution path.

## Run the comparison

    python main.py --benchmark --benchmark-provider ollama --benchmark-model qwen3:4b-instruct-2507-q4_K_M

The report is written to **data/benchmarks/latest.json**. The repository includes a small GPT-6 ChatGPT baseline in **benchmarks/chatgpt_gpt6_baseline.json**. It covers arithmetic, JSON structure, instruction following, clarification, Python syntax/shape, and fact extraction.

This is a small smoke suite, not a broad intelligence benchmark. The bundled GPT-6 baseline responses were produced in this ChatGPT conversation, not through an API call. A pass means the candidate matched the deterministic checks on these cases; it does not prove general superiority, factual reliability, coding skill, or safety.

## Current result

The configured Qwen3 4B Instruct model scored **4/6**, including **3/4 critical checks**. The GPT-6 ChatGPT baseline scored **6/6**, including **4/4 critical checks**. Qwen returned an incorrect arithmetic answer and did not follow the requested date format. AETHER's local-model quality gate is enabled in the local .env file, so Ollama requests are blocked unless a future benchmark for the exact model meets the baseline.

To make a decision, compare the model on the actual task types AETHER will perform. For important coding work, include hidden tests and human review. Do not use an LLM judge as the only correctness measure.

## Enforce the gate

Set this in **.env**:

    AETHER_REQUIRE_MODEL_BENCHMARK=true

With the gate enabled, Ollama requests are blocked unless the exact model has a complete baseline report and meets or exceeds the ChatGPT baseline on the suite, including critical cases. Benchmark requests themselves remain available. Re-run the benchmark after changing models.

## Use ChatGPT manually

The ChatGPT consumer app is not an API endpoint that AETHER can call automatically. No ChatGPT subscription integration is assumed, and this project will not use a paid API without explicit configuration and approval.

For a task that should use ChatGPT:

1. Create the task in AETHER and copy its task ID.
2. Give the task description to ChatGPT and obtain the answer.
3. Save the answer as a UTF-8 text or Markdown file.
4. Import it:

    python main.py --import-contribution TASK_ID --contribution-file .\chatgpt-answer.md
    python main.py --show-task TASK_ID
    python main.py --approve-task TASK_ID
    python main.py --complete-task TASK_ID

Manual contributions go to REVIEW. A human must inspect and approve them; they are not silently marked complete.
