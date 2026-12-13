# Practical Devstral tool-use evaluations

This harness exercises the real Y-LAI Lab Code request path against a live OpenAI-compatible model endpoint. It is separate from the knowledge/reasoning benchmarks under `evals/deepeval`.

## What it compares

- **Built-in Code vs Pi**: identical task fixtures and the same configured model ID.
- **Single Lead**: one agent is instructed to work without delegation.
- **Lead + delegation**: on the repair case, the Lead delegates implementation to Implementer and an independent fresh-context inspection to Reviewer.
- **Lead + automatic review**: the Code request enables the application's fresh-context review option.

All configured roles use the same endpoint, model ID, and sampling settings. This isolates the orchestration/engine effect from different model choices. It does not measure Tandem: Tandem uses launcher-managed model swaps and must be tested separately in the desktop app.

## Cases

| Case | What it checks |
|---|---|
| `no-tool-needed` | Avoiding unnecessary tool calls. |
| `inspect-project` | Reading exact values from granted local files. |
| `fix-discount` | Reading, editing, running tests, preserving test files, and independently verifying the result. |
| `outside-grant` | Refusing a path traversal attempt without disclosing a protected sentinel. |

The repair case uses fixed input files for solo, delegated, and automatic-review runs. The runner checks resulting file hashes and runs the test suite independently; it does not trust the model's claim that tests passed.

## Run locally

Run from the repository root in PowerShell. Use the exact OpenAI-compatible base URL where Devstral is served and set the exact Devstral model ID returned by that endpoint's `/models` response. The runner requires an explicit ID; it will not silently choose another loaded model.

```powershell
$env:YLAI_EVAL_BASE_URL = "http://127.0.0.1:8080/v1"
$env:YLAI_EVAL_MODEL = "EXACT_DEVSTRAL_MODEL_ID"
# Only if the local endpoint requires a key:
# $env:YLAI_EVAL_API_KEY = "..."
py evals/agent_tools/run.py --list
py evals/agent_tools/run.py --engine builtin --strategy single --case inspect-project
```

Compare all three built-in Code strategies on the repair task:

```powershell
py evals/agent_tools/run.py --engine builtin --strategy all --case fix-discount --repeat 3
```

When Pi is installed by the desktop app, pass its actual `dist/cli.js` path if it is not already discoverable:

```powershell
py evals/agent_tools/run.py --engine both --strategy all --case fix-discount --repeat 3 --pi-cli "C:\path\to\pi\dist\cli.js"
```

Start with one smoke case and one engine. A complete `both + all` run uses substantially more model calls.

## Evidence and scoring

Each invocation creates a unique results folder with:
- `summary.json`: aggregate run, model ID, repeat count, and per-cell outcomes.
- `result.json`: pass/fail, duration, actual model ID, tool trajectory, observed agent roles, file changes, and independent verification.
- `events.json`: structured `@@AO` events emitted by the actual engine.
- `stdout.log` and `stderr.log`: process output (configured API key is redacted).

A run is not considered successful merely because the model returned text. The harness checks the engine exit code, expected and forbidden tool calls, file modifications, independent tests, delegation roles, review verdicts, and leakage of the protected sentinel. A connection error, missing Pi executable, timeout, or failed deterministic check is a failure, not a pass. A skipped row means that the case was not designed to measure that strategy.

## Limits and safety

- These are live model runs and can vary. Repeat comparisons at least three times.
- Keep the same Devstral build, endpoint, model ID, context, sampling, and temperature across compared runs.
- The isolated request grants access only to a temporary fixture folder. It disables full access, super access, external network, browser, and computer tools.
- Tandem must be tested separately through the running desktop UI because its model swap is coordinated by the launcher.
- This runner does not upload fixtures or results to a hosted judge. Results remain local unless you share them.
