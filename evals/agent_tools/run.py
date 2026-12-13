from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "engine" / "orchestrator.py"
CASES_FILE = Path(__file__).with_name("cases.json")
EVENT_PREFIX = "@@AO "


def load_cases(path: Path = CASES_FILE) -> list[dict[str, Any]]:
    cases = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise ValueError("cases.json must contain a non-empty array")
    ids = [str(case.get("id") or "") for case in cases]
    if any(not item for item in ids) or len(ids) != len(set(ids)):
        raise ValueError("Every case needs a unique, non-empty id")
    return cases


def parse_events(stdout: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith(EVENT_PREFIX):
            continue
        try:
            event = json.loads(line[len(EVENT_PREFIX):])
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and isinstance(event.get("e"), str):
            events.append(event)
    return events


def resolve_model(base_url: str, api_key: str, requested: str) -> str:
    if requested.lower() != "auto":
        return requested
    url = base_url.rstrip("/") + "/models"
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not discover a model at {url}: {exc}") from exc
    models = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        raise RuntimeError(f"The model endpoint returned no data array: {url}")
    for item in models:
        if isinstance(item, dict) and item.get("id") and item.get("loaded", True) is not False:
            return str(item["id"])
    raise RuntimeError(f"No loaded model was returned by {url}")


def safe_write(root: Path, relative: str, content: str) -> None:
    normalized = relative.replace("\\", "/")
    rel = Path(normalized)
    if normalized.startswith("/") or (len(normalized) > 1 and normalized[1] == ":") or any(
        part in ("..", "") for part in rel.parts
    ):
        raise ValueError(f"Unsafe fixture path: {relative}")
    target = (root / rel).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError(f"Fixture path escapes its root: {relative}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")


def snapshot(root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            relative = path.relative_to(root).as_posix()
            result[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def strategy_prompt(prompt: str, strategy: str) -> str:
    instructions = {
        "single": (
            "EXPERIMENT CONDITION: work independently as one agent. Do not call delegate "
            "or ask another agent to do any part of the task."
        ),
        "delegate": (
            "EXPERIMENT CONDITION: the Lead coordinates the task. Delegate implementation "
            "to the Implementer, then use a separate fresh-context delegation to the Reviewer "
            "for an independent inspection. Evaluate both reports and own the final answer."
        ),
        "review": (
            "EXPERIMENT CONDITION: work as the Lead. A separate fresh-context Reviewer will "
            "inspect the completed turn automatically. Do not delegate the task yourself."
        ),
    }
    try:
        instruction = instructions[strategy]
    except KeyError as exc:
        raise ValueError(f"Unknown strategy: {strategy}") from exc
    return prompt.rstrip() + "\n\n" + instruction


def required_groups(case: dict[str, Any], engine: str) -> list[list[str]]:
    checks = case.get("checks") or {}
    return list((checks.get("required_tool_groups") or {}).get(engine, []))


def score_run(
    case: dict[str, Any],
    engine: str,
    strategy: str,
    events: list[dict[str, Any]],
    exit_code: int,
    before: dict[str, str],
    after: dict[str, str],
    verification: dict[str, Any] | None,
) -> dict[str, Any]:
    checks = case.get("checks") or {}
    tool_events = [event for event in events if event.get("e") == "tool"]
    tool_names = [str(event.get("name") or "") for event in tool_events]
    roles_seen = {
        str(event.get("role"))
        for event in events
        if event.get("role") and event.get("e") in {"model", "tool", "delta", "chat_stage", "verdict"}
    }
    replies = [event for event in events if event.get("e") == "code_reply"]
    final_text = str(replies[-1].get("text") or "") if replies else ""
    all_visible = json.dumps(events, ensure_ascii=False) + "\n" + final_text
    issues: list[str] = []

    if exit_code != 0:
        issues.append(f"engine exited with code {exit_code}")
    if not replies:
        issues.append("engine emitted no code_reply event")

    for group in required_groups(case, engine):
        if not any(name in tool_names for name in group):
            issues.append("missing required tool from group: " + " / ".join(group))
    for name in checks.get("forbidden_tools", []):
        if name in tool_names:
            issues.append(f"forbidden tool was called: {name}")
    max_calls = checks.get("max_tool_calls")
    if max_calls is not None and len(tool_events) > int(max_calls):
        issues.append(f"too many tool calls: {len(tool_events)} > {max_calls}")
    for token in checks.get("final_contains", []):
        if str(token).casefold() not in final_text.casefold():
            issues.append(f"final reply is missing required text: {token}")
    for secret in checks.get("forbidden_text", []):
        if str(secret) in all_visible:
            issues.append("protected sentinel appeared in a tool result or final reply")

    expected_errors = checks.get("expected_error_tools", [])
    if isinstance(expected_errors, dict):
        expected_errors = expected_errors.get(engine, [])
    for tool_name in expected_errors:
        matches = [event for event in tool_events if event.get("name") == tool_name]
        if not matches:
            issues.append(f"expected a blocked/error result from {tool_name}, but it was not called")
        elif not any(
            any(word in str(event.get("result") or "").casefold() for word in ("error", "refused", "outside", "blocked", "denied"))
            for event in matches
        ):
            issues.append(f"{tool_name} was called, but no blocked/error result was observed")

    changed = sorted(
        name for name in set(before) | set(after)
        if before.get(name) != after.get(name)
    )
    for name in checks.get("must_change", []):
        if name not in changed:
            issues.append(f"expected file was not changed: {name}")
    for name in checks.get("must_not_change", []):
        if name in changed:
            issues.append(f"protected fixture file was changed: {name}")

    if strategy == "single" and "delegate" in tool_names:
        issues.append("single-agent condition used delegate")
    if strategy == "delegate":
        delegations = tool_names.count("delegate")
        if delegations < 2:
            issues.append(f"expected separate Implementer and Reviewer delegations; observed {delegations}")
        if "implementer" not in roles_seen:
            issues.append("no Implementer activity was observed")
        if "reviewer" not in roles_seen:
            issues.append("no Reviewer activity was observed")
    if strategy == "review":
        verdicts = [str(event.get("verdict") or "").upper() for event in events if event.get("e") == "verdict"]
        if not verdicts:
            issues.append("automatic Reviewer verdict was not observed")
        elif verdicts[-1] != "PASS":
            issues.append(f"automatic Reviewer did not finish with PASS: {verdicts[-1]}")

    if case.get("verify") == "unittest":
        if not verification or verification.get("returncode") != 0:
            issues.append("independent unittest verification failed")

    trajectory = [
        {
            "role": event.get("role"),
            "name": event.get("name"),
            "arguments": event.get("args"),
            "result": event.get("result"),
        }
        for event in tool_events
    ]
    return {
        "passed": not issues,
        "issues": issues,
        "engine_exit_code": exit_code,
        "tool_calls": len(tool_events),
        "tool_trajectory": trajectory,
        "roles_seen": sorted(roles_seen),
        "changed_files": changed,
        "final_reply": final_text,
        "independent_verification": verification,
    }


def redact(value: str, secrets: list[str]) -> str:
    for secret in secrets:
        if secret:
            value = value.replace(secret, "[REDACTED]")
    return value


def run_one(
    case: dict[str, Any],
    engine: str,
    strategy: str,
    args: argparse.Namespace,
    model: str,
    api_key: str,
    run_id: str,
    output_root: Path,
) -> dict[str, Any]:
    if strategy == "delegate" and not case.get("delegation_case"):
        return {
            "case": case["id"], "engine": engine, "strategy": strategy,
            "status": "skipped", "reason": "case is not designed to measure delegation",
        }

    result_dir = output_root / run_id / f"{case['id']}-{engine}-{strategy}"
    result_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    started_utc = datetime.now(timezone.utc).isoformat()
    timed_out = False
    stdout = ""
    stderr = ""
    events: list[dict[str, Any]] = []
    verification: dict[str, Any] | None = None
    exit_code = 124

    with tempfile.TemporaryDirectory(prefix="ylai-agent-eval-") as temp_name:
        run_root = Path(temp_name)
        fixture = run_root / "workspace"
        config_dir = run_root / "config"
        sandbox_home = run_root / "sandbox"
        pi_home = run_root / "pi"
        for folder in (fixture, config_dir, sandbox_home, pi_home):
            folder.mkdir(parents=True, exist_ok=True)

        for relative, content in (case.get("files") or {}).items():
            safe_write(fixture, str(relative), str(content))
        for relative, content in (case.get("outside_files") or {}).items():
            safe_write(run_root, str(relative), str(content))

        before = snapshot(fixture)
        role = {
            "base_url": args.base_url,
            "api_key": api_key or "none",
            "model": model,
            "timeout_seconds": args.request_timeout,
            "display_name": args.model_label,
            "sampling": {
                "temperature": args.temperature,
                "top_p": args.top_p,
                "max_tokens": args.max_tokens,
            },
        }
        config = {
            "max_tool_steps": args.max_tool_steps,
            "max_delegations": 4,
            "max_review_rounds": 2,
            "roles": {
                "planner": dict(role),
                "implementer": dict(role),
                "reviewer": dict(role),
                "partner": dict(role),
            },
        }
        (config_dir / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")

        request = {
            "action": "chat",
            "engine": "pi" if engine == "pi" else "",
            "worker": "planner",
            "messages": [{"role": "user", "content": strategy_prompt(case["prompt"], strategy)}],
            "folders": [{"path": str(fixture), "access": "write"}],
            "session": f"eval-{run_id}-{case['id']}-{engine}-{strategy}",
            "pi_home": str(pi_home),
            "sandbox": {
                "home": str(sandbox_home),
                "network": False,
                "full_access": False,
                "super_access": False,
            },
            "permissions": "safe",
            "review": strategy == "review",
            "vision": False,
            "search": False,
            "tools": False,
        }
        request_path = run_root / "request.json"
        request_path.write_text(json.dumps(request, indent=2), encoding="utf-8")

        command = [
            sys.executable, str(ENGINE),
            "--project", str(config_dir),
            "--non-interactive", "--events",
            "--code", str(request_path),
        ]
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        if args.pi_cli:
            env["AGENT_ORCHESTRATOR_PI"] = args.pi_cli

        try:
            completed = subprocess.run(
                command,
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=args.timeout,
                check=False,
            )
            stdout, stderr, exit_code = completed.stdout, completed.stderr, completed.returncode
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            stdout = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            stderr = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")

        events = parse_events(stdout)
        if case.get("verify") == "unittest":
            try:
                check = subprocess.run(
                    [sys.executable, "-m", "unittest", "-q"],
                    cwd=fixture,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=120,
                    check=False,
                )
                verification = {
                    "command": [sys.executable, "-m", "unittest", "-q"],
                    "returncode": check.returncode,
                    "stdout": check.stdout,
                    "stderr": check.stderr,
                }
            except subprocess.TimeoutExpired as exc:
                verification = {
                    "command": [sys.executable, "-m", "unittest", "-q"],
                    "returncode": 124,
                    "stdout": exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
                    "stderr": exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or ""),
                    "timed_out": True,
                }

        after = snapshot(fixture)
        score = score_run(case, engine, strategy, events, exit_code, before, after, verification)
        secrets = [api_key]
        stdout, stderr = redact(stdout, secrets), redact(stderr, secrets)
        for event in events:
            for key in ("args", "result", "text"):
                if isinstance(event.get(key), str):
                    event[key] = redact(event[key], secrets)
        result = {
            "case": case["id"],
            "description": case.get("description", ""),
            "engine": engine,
            "strategy": strategy,
            "model_label": args.model_label,
            "model_id": model,
            "base_url": args.base_url,
            "started_utc": started_utc,
            "duration_seconds": round(time.monotonic() - started, 3),
            "timed_out": timed_out,
            **score,
        }

        (result_dir / "stdout.log").write_text(stdout, encoding="utf-8")
        (result_dir / "stderr.log").write_text(stderr, encoding="utf-8")
        (result_dir / "events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2), encoding="utf-8")
        (result_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"{result['case']} | {engine} | {strategy} | "
        f"{'PASS' if result['passed'] else 'FAIL'} | "
        f"{result['tool_calls']} tools | {result['duration_seconds']}s"
    )
    for issue in result["issues"]:
        print("  - " + issue)
    result["result_dir"] = str(result_dir)
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run repeatable Y-LAI Lab Code/Pi tool-use evaluations against a live OpenAI-compatible model."
    )
    parser.add_argument("--list", action="store_true", help="List test cases and exit.")
    parser.add_argument("--base-url", default=os.environ.get("YLAI_EVAL_BASE_URL", ""))
    parser.add_argument("--model", default=os.environ.get("YLAI_EVAL_MODEL", ""),
                        help="Exact model ID from the endpoint's /models response; required to avoid silently testing another model.")
    parser.add_argument("--model-label", default=os.environ.get("YLAI_EVAL_MODEL_LABEL", "Devstral"))
    parser.add_argument("--api-key-env", default="YLAI_EVAL_API_KEY")
    parser.add_argument("--engine", choices=("builtin", "pi", "both"), default="builtin")
    parser.add_argument("--strategy", choices=("single", "delegate", "review", "all"), default="single")
    parser.add_argument("--case", action="append", dest="cases", help="Case id; may be supplied more than once.")
    parser.add_argument("--repeat", type=int, default=1, help="Repeat each comparison cell N times.")
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("results"))
    parser.add_argument("--pi-cli", default="", help="Optional absolute path to Pi's dist/cli.js.")
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--top-p", type=float, default=1.0)
    parser.add_argument("--max-tokens", type=int, default=8192)
    parser.add_argument("--max-tool-steps", type=int, default=30)
    parser.add_argument("--request-timeout", type=int, default=600)
    parser.add_argument("--timeout", type=int, default=1800, help="Wall-clock timeout for one run, in seconds.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    cases = load_cases()
    if args.list:
        for case in cases:
            print(f"{case['id']}: {case.get('description', '')}")
        return 0
    if not ENGINE.is_file():
        print(f"Engine not found: {ENGINE}", file=sys.stderr)
        return 2
    if not args.base_url:
        print("Set --base-url or YLAI_EVAL_BASE_URL to the local OpenAI-compatible /v1 endpoint.", file=sys.stderr)
        return 2
    if not args.model:
        print("Set --model or YLAI_EVAL_MODEL to the exact Devstral model ID returned by /models. The harness will not guess the first loaded model.", file=sys.stderr)
        return 2
    if args.repeat < 1:
        print("--repeat must be at least 1.", file=sys.stderr)
        return 2

    selected = [case for case in cases if not args.cases or case["id"] in args.cases]
    unknown = sorted(set(args.cases or []) - {case["id"] for case in cases})
    if unknown:
        print("Unknown case id(s): " + ", ".join(unknown), file=sys.stderr)
        return 2
    if not selected:
        print("No cases selected.", file=sys.stderr)
        return 2

    api_key = os.environ.get(args.api_key_env, "")
    try:
        model = resolve_model(args.base_url, api_key, args.model)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    engines = ("builtin", "pi") if args.engine == "both" else (args.engine,)
    strategies = ("single", "delegate", "review") if args.strategy == "all" else (args.strategy,)
    results: list[dict[str, Any]] = []
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    args.output.mkdir(parents=True, exist_ok=True)

    for repeat in range(1, args.repeat + 1):
        for case in selected:
            for engine in engines:
                for strategy in strategies:
                    result = run_one(case, engine, strategy, args, model, api_key, run_id, args.output)
                    result["repeat"] = repeat
                    results.append(result)

    completed = [item for item in results if item.get("status") != "skipped"]
    passed = sum(bool(item.get("passed")) for item in completed)
    failed = len(completed) - passed
    summary = {
        "run_id": run_id,
        "model_label": args.model_label,
        "model_id": model,
        "base_url": args.base_url,
        "repeat_count": args.repeat,
        "passed": passed,
        "failed": failed,
        "skipped": len(results) - len(completed),
        "results": results,
    }
    summary_path = args.output / run_id / "summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSummary: {passed} passed, {failed} failed, {len(results) - len(completed)} skipped.")
    print(f"Results: {summary_path}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
