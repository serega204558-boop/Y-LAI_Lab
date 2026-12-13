# Y-LAI Lab — session handoff

Updated: 2026-12-13

## User's actual objective

The goal is not to produce benchmark reports. The goal is to make Y-LAI Lab a reliable Windows application-development system: it should take a task, plan the product, design a polished modern UI, implement it, run it, test it, diagnose failures, fix them, and deliver a working build.

The assistant chooses engineering tools, models and orchestration. Do not make the user choose frameworks or agent roles unless a product requirement genuinely needs clarification. Prioritize a finished, visually strong, functional application over agent discussion or benchmark scores.

The user is frustrated by repeated preparation and lost context between chats. Read this handoff first in future sessions and continue from the exact state below. Do not restart discovery from scratch.

## PC — verified live on 2026-12-13

- Windows 11 IoT Enterprise LTSC, build 10.0.26100.
- NVIDIA GeForce RTX 5070 Ti, 16,303 MiB reported by nvidia-smi; driver 621.01.
- AMD Ryzen 7 7800X3D, 8 cores / 16 threads.
- 31.1 GiB usable RAM; 20.2 GiB free at initial inventory.
- Y-LAI Lab installed app v1.0.0 at `K:\aI pROGI\Y-LAI Lab`.
- Active source snapshot: `K:\aI pROGI\Y-LAI Lab\Source` (not a Git checkout).
- Active runtime engine: `K:\aI pROGI\Y-LAI Lab\engine\orchestrator.py`.
- Runtime Python: `Runtime\Python313\python.exe`.
- llama.cpp server: `Runtime\llama.cpp\llama-server.exe`.
- The old `K:\aI pROGI\agent-orchestrator` is an old Electron installer folder, not a source Git repository.
- Desktop Commander device `Serega` is online. ID is stored in the tool/account, but don't waste remote calls; DC usage was already at 98% of the monthly allowance during this session.

## Models and live endpoints — verified

**Loaded programming model:**
- Devstral Small 2 24B Instruct 2512, GGUF IQ4_XS.
- File: `Models/Programming/Devstral/mistralai_Devstral-Small-2-24B-Instruct-2512-IQ4_XS.gguf`.
- File size 11.88 GiB; API meta: 23.57B parameters, 12.75 GB, IQ4_XS 4.25 bpw.
- Running `llama-server` at `http://127.0.0.1:8899/v1`, model ID is the full GGUF path.
- Context configured to 8192; training context in model metadata 393216.
- Initial GPU use 13,836 MiB / 16,303 MiB; only about 2.1 GiB free.
- A real POST to `/v1/chat/completions` returned exact `DEVSTRAL_LIVE_OK` in 0.23 seconds.

**Other installed model files:**
- Ollama: `qwen3.5:9b`, Q4_K_M, 6.6 GB. Ollama API at `http://127.0.0.1:11434`.
- DotNet Coder 14B Q4_K_M, 8.37 GB.
- Mellum 2.1 12B A2.5B Thinking Q4_K_M, 7.52 GB.
- UTRL 4B Q4_K_M, 2.53 GB.
- VulnLLM-R 7B Q4_K_M, 4.36 GB.
- UI2Code_N Safetensors, four shards about 19.2 GB total.
- SecureBERT Safetensors, about 0.56 GB.
- UI2Code_N and SecureBERT are marked `runtime-pending` in ModelCatalog; adapters exist at `Services/UI2Code/generate_ui.py` and `Services/Security/classify_code.py`, but picker is hidden.
- No server on port 8080 at inventory time. A stale custom worker points to unavailable `qwen3.8-flash-next-iq3_xxs` at that endpoint.
- Do NOT claim Qwen4-35B-A3B is installed; inventory found no such file or endpoint.
- The model catalog specifies `RuntimePolicy: one-chat-model-at-a-time`. Keep model switching sequential on this 16GB GPU. Do not try to hold all specialists on the GPU simultaneously.

## Current worker and workflow settings — verified

From `Data/settings.json`:
- `WorkflowMode=tri`
- `MultiModel=never`
- `ChatWorker=devstral`
- `CodeTalkWorker=devstral`
- `SelectedWorker=planner`
- `RoleAgents`: implementer maps to `dotnet`, reviewer maps to `mellum`.
- `TandemAuto=True`.

From `Data/worker-config.json`:
- Custom workers devstral, mellum, dotnet, utrl, vulnllm each have the correct GGUF path and local endpoint on port 8899.
- Built-in planner/implementer/reviewer entries are stale template-style Qwen3.5 settings also pointed at 8899. Confirm actual worker resolution before treating these entries as active.
- One custom qwen3.8 worker points to unavailable port 8080; likely stale.
- Sequential loading is required to fit the GPU.

## Repository and branches

- Repo: `serega204558-boop/Y-LAI_Lab`.
- Protected working branch: `codex/audit-code-tool-routing`. Do not change unnecessarily.
- Practical evaluation branch: `codex/devstral-practical-evals`.
- Branch link: https://github.com/serega204558-boop/Y-LAI_Lab/tree/codex/devstral-practical-evals
- Practical harness added at `evals/agent_tools/` with fixed fixtures for no-tool, inspect, repair, and path-traversal/sentinel-leak cases; tests at `tests/test_agent_tool_eval_harness.py`.
- Harness can compare built-in Code/Pi and single/delegate/review strategies against the same explicit live model ID. Results are local unless deliberately shared.
- Last fully successful CI before the handoff-file commit: run `49055297735`, commit `99e688796b30495e23f1d809761c44aef3475e76`; Windows Python test suite: **754 passed, 19 skipped, OK**.
- A `SESSION_HANDOFF.md` commit itself was added as `4ed94214d3af05cc564ded12f6b4e87a3dd46444`; its workflow was in progress when last checked. Recheck if desired.

## Real local end-to-end attempt — important result

A clean test workspace was created without modifying the original TaskTracker:
- Workspace: `K:\aI pROGI\Y-LAI Lab\Projects\TaskTracker_Fresh_20261213_073440`.
- Separate runner config/log folder: `K:\aI pROGI\Y-LAI Lab\Projects\_YLAI_DevstralRun_20261213_073440`.
- Original baseline preserved at `Projects\TaskTracker`.
- The request ran the installed real engine:
  `Runtime\Python313\python.exe engine\orchestrator.py --project <run-config> --code <request.json> --events --non-interactive`.
- Required env var was set to the installed llama-server:
  `AGENT_ORCHESTRATOR_LLAMA_SERVER=K:\aI pROGI\Y-LAI Lab\Runtime\llama.cpp\llama-server.exe`.
- Request used Devstral as Lead and role_agents mapping implementer=`dotnet`, reviewer=`mellum`; safe file permissions confined to the new workspace; no network/full/super access.
- Devstral successfully launched, read PROJECT.md and TASK.md, and used actual Code tools (`read_file`, `todo`, `write_file`) inside the granted directory.
- Y-LAI switched the active llama-server to DotNet Coder 14B for a separate Implementer stage. Therefore local model handoff and role dispatch did occur.
- **The multi-agent task did not complete.** The Implementer returned malformed/plain-text tool-protocol content containing a `start_project` tool description instead of implementing files. The Lead then resumed, reread the task/project files, and the next llama.cpp call failed with HTTP 500 because the Jinja chat template rejected non-alternating message roles (`After the optional system message, conversation roles must alternate user and assistant roles except for tool calls and results`).
- Mellum Reviewer was never reached. This is a reproduced integration/orchestration defect, not a successful multi-agent run.
- Files in the fresh workspace at last inspection were incomplete: `LocalTaskTracker.csproj`, a truncated `Program.cs`, copied PROJECT.md/TASK.md and engine thinking metadata. No verified final build or test pass. The last combined status command was still building when output was read; no build success was observed.
- No original project files or Y-LAI app settings were intentionally modified by this test.

## Original TaskTracker baseline

Existing `Projects\TaskTracker` has a Release build that succeeded with zero warnings and zero errors, but the product is incomplete:
- Completion checkbox is disabled.
- All/Active/Completed filter ComboBox is not wired.
- Search only covers title, not notes.
- Filtering reloads from disk and can discard in-memory state.
- Corrupt JSON is silently replaced with an empty list in the current storage code.
- No proper independent test project exists.
- UI is basic/default-looking, not a polished 2026 design.
Its initial build log recorded a WPF XAML error: standard WPF TextBox does not support `PlaceholderText`. This was a useful real-world example of a model-generated framework mistake.

## Engineering conclusion / exact next actions

1. **Do not declare multi-agent development proven yet.** The first true local task exposed a failure in subagent tool-call protocol / message assembly.
2. Keep the original application, settings and baseline TaskTracker untouched.
3. First isolate single-Agent Devstral in a fresh new workspace (or restart the current fresh workspace after backing it up) to verify it can create complete files, compile, test and correct itself without delegation.
4. Debug delegated subagent protocol separately: inspect how `delegate` packages subagent messages/tool results, role-specific prompts/tools, and how the Lead appends them back into its message list. Ensure returned tool calls are normalized/executed or passed as plain assistant text correctly; never replay a subagent tool schema as if it were the Lead's tool call.
5. Add transcript validation before sending messages to llama.cpp: enforce legal role alternation and correct tool-call/tool-result pairing; log a concise diagnostic if invalid rather than relying on an HTTP 500 from Jinja.
6. Re-test the same fixture after the fix with actual DotNet Implementer and independent Mellum Reviewer. Capture role events, model IDs, tool calls, file changes, build/test output and reviewer findings.
7. Only then exercise Tandem separately (launcher controls model swaps) and compare it with delegation.
8. Keep model usage sequential; consider Qwen3.5 9B as a lightweight utility/planner or independent review option, and use DotNet/Mellum as specialists, but choose based on measured results rather than model labels.
9. After stability, test a realistic task from requirements through modern UI, implementation, launch, automated tests, repairs, and Windows build.
10. Update this handoff after meaningful milestones so future chats resume from facts, not guesses.

## Working rules

- User's time matters. Batch independent remote diagnostics, avoid repeat reads and use logs/outputs in one pass.
- Desktop Commander monthly usage was 98% used at the end of the current session; do not make further remote calls in this session unless essential. Use GitHub/other low-cost methods where possible.
- Do not claim a model/tool/workflow works until observed in a live run.
- Do not download, delete or replace models without evidence and a clear reason.
- Keep the user informed in Russian, directly and concretely.
- This file is the continuity record: read it at the start of the next chat before asking the user to repeat context.
