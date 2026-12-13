import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.agent_tools.run import (
    load_cases,
    parse_events,
    safe_write,
    score_run,
    snapshot,
    strategy_prompt,
    build_parser,
)


class AgentToolEvalHarnessTests(unittest.TestCase):
    def test_cases_have_unique_ids_and_cover_required_scenarios(self):
        cases = load_cases()
        ids = {case["id"] for case in cases}
        self.assertEqual(len(ids), len(cases))
        self.assertTrue({"no-tool-needed", "inspect-project", "fix-discount", "outside-grant"} <= ids)

    def test_structured_events_ignore_console_noise_and_invalid_json(self):
        stdout = (
            "ordinary log line\n"
            '@@AO {"e":"tool","role":"planner","name":"read_file","args":"{}","result":"ok"}\n'
            "another log line\n"
            "@@AO not-json\n"
            '@@AO {"e":"code_reply","role":"planner","text":"done"}\n'
        )
        events = parse_events(stdout)
        self.assertEqual([event["e"] for event in events], ["tool", "code_reply"])
        self.assertEqual(events[0]["name"], "read_file")

    def test_fixture_writer_rejects_parent_and_absolute_paths(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            with self.assertRaises(ValueError):
                safe_write(root, "../escape.txt", "no")
            with self.assertRaises(ValueError):
                safe_write(root, str(root / "escape.txt"), "no")
            safe_write(root, "nested/ok.txt", "yes")
            self.assertEqual((root / "nested" / "ok.txt").read_text(encoding="utf-8"), "yes")

    def test_model_id_must_be_explicit_instead_of_guessing_first_loaded_model(self):
        args = build_parser().parse_args(["--base-url", "http://127.0.0.1:8080/v1"])
        self.assertEqual(args.model, "")

    def test_strategy_conditions_are_explicit_and_distinct(self):
        prompt = "Fix the issue."
        solo = strategy_prompt(prompt, "single")
        delegated = strategy_prompt(prompt, "delegate")
        reviewed = strategy_prompt(prompt, "review")
        self.assertIn("Do not call delegate", solo)
        self.assertIn("Implementer", delegated)
        self.assertNotEqual(delegated, reviewed)
        self.assertIn("Reviewer", reviewed)

    def test_scoring_detects_missing_reviewer_and_protected_file_changes(self):
        case = {
            "checks": {"must_not_change": ["tests.py"]},
            "delegation_case": True,
        }
        events = [
            {"e": "tool", "role": "planner", "name": "delegate", "args": "", "result": "ok"},
            {"e": "chat_stage", "role": "implementer"},
            {"e": "tool", "role": "planner", "name": "delegate", "args": "", "result": "ok"},
            {"e": "code_reply", "role": "planner", "text": "finished"},
        ]
        score = score_run(case, "builtin", "delegate", events, 0,
                          {"tests.py": "before"}, {"tests.py": "after"}, None)
        self.assertFalse(score["passed"])
        self.assertTrue(any("Reviewer" in issue for issue in score["issues"]))
        self.assertTrue(any("tests.py" in issue for issue in score["issues"]))

    def test_snapshot_hashes_file_content(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "a.txt").write_text("one", encoding="utf-8")
            before = snapshot(root)
            (root / "a.txt").write_text("two", encoding="utf-8")
            after = snapshot(root)
            self.assertNotEqual(before, after)


if __name__ == "__main__":
    unittest.main()
