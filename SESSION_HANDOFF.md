# Y-LAI Lab — session handoff

Updated: 2026-12-13

## User's actual objective

The goal is not to produce benchmark reports. The goal is to make Y-LAI Lab a reliable Windows application-development system: it should take a task, plan the product, design a polished modern UI, implement it, run it, test it, diagnose failures, fix them, and deliver a working build.

The assistant chooses the engineering tools and orchestration. Do not make the user choose frameworks or agent roles unless a product requirement genuinely needs clarification. Prioritize a finished, visually strong, functional application over agent discussion or benchmark scores.

## User PC (previously provided)

- NVIDIA GeForce RTX 5070 Ti, 16 GB VRAM
- AMD Ryzen 7 7800X3D, 8 cores / 16 threads
- 32 GB system RAM

## Previously confirmed local model information (not re-verified in this session)

- Most recently confirmed model: `Qwen4-35B-A3B UD-IQ4_XS`, provider `strata-local`.
- Earlier Strata setup also mentioned `sc117-iq3_s`; treat it as a separate model/configuration unless local diagnostics prove otherwise.
- Do not download, delete, or replace models before inventorying installed models, exact model IDs, endpoints, quantization, context and memory use.
- Evaluate the downloaded Qwen model first; compare a coding-specialist model only if measured results justify the disk/RAM/VRAM cost.

## Repository state

- Repository: `serega204558-boop/Y-LAI_Lab`
- Protected working branch: `codex/audit-code-tool-routing`
- Isolated practical-evaluation branch: `codex/devstral-practical-evals`
- Latest known branch commit before this handoff: `99e688796b30495e23f1d809761c44aef3475e76`
- Branch link: https://github.com/serega204558-boop/Y-LAI_Lab/tree/codex/devstral-practical-evals
- Do not make unnecessary changes to the protected working branch.

## Completed

- Added `evals/agent_tools/` live model evaluation harness, fixed task fixtures, README and local-results ignore rules.
- Harness is designed to compare built-in Code and Pi with the same model endpoint/ID, plus single Lead, delegation and fresh-context review strategies.
- Harness requires an explicit model ID and writes local evidence: summaries, trajectories/events and stdout/stderr logs.
- The evaluation fixtures isolate tool access to temporary directories and include a path-traversal / secret-leak check.
- Latest GitHub Actions run on the evaluation branch: run `49055297735`, commit `99e6887...`, completed successfully.
- CI ran 754 Python tests; 19 were skipped; result: OK.
- CI validates repository tests and harness utilities. It does NOT mean a live local model run has happened.

## Current blocker

Desktop Commander device `Serega` is registered but Offline (last seen roughly four hours before this handoff; app version 0.3.6). Therefore no fresh inspection of the local PC or model endpoint was possible in this session.

Official reconnect instructions:
https://desktopcommander.app/help/troubleshooting/remote-cant-find-computer
https://desktopcommander.app/help/devices/connect-computer

For the terminal-based Windows Remote agent, start the existing **Desktop Commander Remote** shortcut if setup created one. Otherwise, in PowerShell run the official setup command:
```powershell
irm -ErrorAction Stop https://raw.githubusercontent.com/wonderwhy-er/DesktopCommanderMCP/main/scripts/remote/remote-windows.ps1 | iex
```
Wait for `Device ready` and keep the terminal open. If using the Launcher app rather than the terminal agent, check its tray icon and Device status instead.

## Exact next actions

1. Recheck Desktop Commander device status. Do not spend remote calls while it remains Offline.
2. Once Online, run ONE bundled, read-only PowerShell diagnostic to collect:
   - installed/running model servers and their ports;
   - local `/models` responses from likely OpenAI-compatible endpoints (especially the previously used Strata endpoint at `http://127.0.0.1:8080/v1`);
   - exact model IDs, model files/quantizations where discoverable, context and launch parameters;
   - GPU model/VRAM use, system RAM, and relevant processes;
   - installed engines/CLI paths for Y-LAI Lab (built-in Code and Pi).
3. Do not alter settings or download/replace models during inventory.
4. Choose the most suitable current model/runtime configuration for 16 GB VRAM and 32 GB RAM based on observed data, not guesswork.
5. Run a real local-model smoke task through Y-LAI Lab, then practical tool-use cases. Keep live model results distinct from CI.
6. Fix concrete integration defects on the isolated branch, verify them, and then exercise a real end-to-end software task: requirements → polished UI → implementation → launch → tests → repair → Windows build.
7. Only promote stable, verified changes after evidence supports them.

## Working rules

- Keep the user's time and Desktop Commander remote-call budget in mind. Batch independent checks into one call and avoid rereading logs/files.
- Do not claim a model, tool, or end-to-end workflow works until it has actually been run and observed.
- No model deletion/replacement without evidence and a clear reason.
- Keep the user informed in Russian, directly and concretely.
- This handoff is the continuity record: read it at the start of the next chat before asking the user to repeat context.
