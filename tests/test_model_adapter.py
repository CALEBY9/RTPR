from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
from threading import Thread

import pytest
import yaml
from typer.testing import CliRunner

from papertriage.cli import app
from papertriage.demo import DemoRouter, create_pdfs
from papertriage.engine import resource
from papertriage.schema import AuditDraft, ScreenDraft
from papertriage.source import read_source


@pytest.mark.skipif(find_spec("litellm") is None, reason="install the optional model adapter")
def test_batch_through_local_model_endpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPERTRIAGE_TEST_KEY", "local-test-placeholder")
    inputs = tmp_path / "inputs"
    path = create_pdfs(tmp_path / "synthetic")[0]
    inputs.mkdir()
    (inputs / "valid.pdf").write_bytes(path.read_bytes())
    (inputs / "bad.pdf").write_bytes(b"This file is not a PDF")
    paper = read_source(path)
    demo = DemoRouter()
    screen = demo.ask("screen", "", {"paper": paper.context("screen", 7000)}, ScreenDraft)
    audit = demo.ask("audit", "", {"paper": paper.context("audit", 7000)}, AuditDraft)
    responses = iter(["invalid JSON", screen.model_dump_json(), audit.model_dump_json()])
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            reply = {
                "id": "chatcmpl-papertriage-test",
                "created": 0,
                "object": "chat.completion",
                "model": body["model"],
                "choices": [{
                    "index": 0,
                    "message": {"role": "assistant", "content": next(responses)},
                    "finish_reason": "stop",
                }],
            }
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        model_options = {
            "model": "openai/gpt-4o-mini",
            "api_base": f"http://127.0.0.1:{server.server_port}/v1",
            "api_key_env": "PAPERTRIAGE_TEST_KEY",
            "response_mode": "schema",
            "context_chars": 7000,
        }
        models = tmp_path / "models.yaml"
        models.write_text(yaml.safe_dump({"screen": model_options, "audit": model_options, "timeout_seconds": 10}))
        anchor = tmp_path / "anchor.yaml"
        anchor.write_text(resource("anchor.yaml"), encoding="utf-8")
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = CliRunner().invoke(app, [
                "run", str(inputs), "--anchor", str(anchor), "--models", str(models),
                "--workspace", str(tmp_path),
            ])
        finally:
            server.shutdown()
            thread.join()

    assert result.exit_code == 1, result.output
    assert "errors=1" in result.output
    assert "A valid.pdf" in result.output
    assert len(requests) == 3
    assert {request["response_format"]["type"] for request in requests} == {"json_schema"}
    assert "Previous output failed local validation" in requests[1]["messages"][0]["content"]
