import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engine"
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

import orchestrator


def fetch_call(url: str) -> dict:
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [{
            "id": "fetch",
            "type": "function",
            "function": {"name": "fetch_page", "arguments": json.dumps({"url": url})},
        }],
    }


class CodeToolRoutingTests(unittest.TestCase):
    def test_fetch_page_rejects_local_file_urls_with_file_tool_guidance(self):
        with patch.object(orchestrator, "web_request") as web_request:
            with self.assertRaisesRegex(orchestrator.WorkflowError, "cannot read local files.*read_file"):
                orchestrator.fetch_page("file:///C:/project/01_ORCHESTRATOR.txt")
            web_request.assert_not_called()

    def test_fetch_page_repeat_signature_uses_page_content_not_url(self):
        first = orchestrator.repeat_key("fetch_page", '{"url":"https://example.com/a"}', "same page")
        second = orchestrator.repeat_key("fetch_page", '{"url":"https://example.com/b"}', "same page")
        self.assertEqual(first, second)
        self.assertNotEqual(
            orchestrator.repeat_key("read_file", '{"path":"a.txt"}', "same page"),
            orchestrator.repeat_key("read_file", '{"path":"b.txt"}', "same page"),
        )
        self.assertEqual(orchestrator.repeat_limits("fetch_page"), (1, 1))

    def test_code_loop_stops_fetching_identical_content_under_different_urls(self):
        urls = [
            "https://example.com/a",
            "https://example.com/b",
            "https://example.com/c",
        ]

        class Client:
            cut_off = False
            title = "Lead"

            def __init__(self):
                self.replies = [fetch_call(url) for url in urls]
                self.last_inputs = []
                self.calls = 0

            def ensure_model(self, role, interactive):
                return "test-model"

            def complete(self, model, messages, sampling, tools=None):
                self.calls += 1
                self.last_inputs.append(str(messages[-1].get("content") or ""))
                return self.replies.pop(0)

        client = Client()
        tool = orchestrator.function_tool(
            "fetch_page",
            "Fetch a public page",
            {"url": {"type": "string"}},
            ["url"],
        )
        with (
            patch.object(orchestrator, "role_settings", lambda config, role: (client, {})),
            patch.object(orchestrator, "emit", lambda event, **data: None),
        ):
            with self.assertRaisesRegex(orchestrator.WorkflowError, "identical page content"):
                orchestrator.code_loop(
                    {},
                    "planner",
                    "System",
                    [{"role": "user", "content": "Read the local project file."}],
                    [tool],
                    {"fetch_page": lambda url: "same page"},
                )

        self.assertEqual(client.calls, 3)
        self.assertIn("REPEATED PAGE RESULT", client.last_inputs[2])


if __name__ == "__main__":
    unittest.main()
