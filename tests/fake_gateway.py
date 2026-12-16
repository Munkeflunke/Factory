"""Run the real gateway with a scripted model. Used only by test_codex_path."""
import http.client
import io
import json
import os
import sys

sys.path.insert(0, "/")
import bridge

PLAN = json.loads(os.environ["FAKE_PLAN"])
count = 0
BUILD = r"""cd "$(echo application/*)" && mkdir -p tests
(ls -A /workspace; ls -A /workspace/application) > visible.txt
printf 'def add(a, b):\n    return a + b\n' > calc.py
printf 'import sys, unittest\nsys.path.insert(0, __file__.rsplit("/", 2)[0])\nfrom calc import add\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n' > tests/test_calc.py"""


class Reply(io.BytesIO):
    status = 200


def stream(*events):
    return Reply("".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode())


class Upstream:
    def __init__(self, *_, **__):
        pass

    def request(self, method, path, data, headers):
        global count
        count += 1
        body = json.loads(data)
        assert body["max_output_tokens"] == PLAN["max_output"]
        usage = dict(input_tokens=100, output_tokens=7, total_tokens=107,
                     input_tokens_details=dict(cached_tokens=40))
        start = {"type": "response.created", "response": {"id": f"r{count}"}}
        if str(count) in PLAN.get("status", {}):
            self.reply = Reply(b'{"error":{"code":"rate_limit_exceeded","message":"private detail"}}')
            self.reply.status = PLAN["status"][str(count)]
            return
        if count == PLAN.get("cut_off"):
            self.reply = stream(start, {"type": "response.incomplete", "response": {
                "id": f"r{count}", "status": "incomplete",
                "incomplete_details": {"reason": "max_output_tokens"}, "usage": usage}})
            return
        if count >= PLAN.get("finish", 10**6):
            item = {"type": "message", "role": "assistant", "id": f"m{count}", "content": [
                {"type": "output_text", "text": "FACTORY_RESULT: done\nFACTORY_SUMMARY: Added a calculator"}]}
        else:
            command = BUILD if count == 1 else f"echo {count} > application/*/step.txt"
            item = {"type": "function_call", "id": f"f{count}", "call_id": f"c{count}",
                    "name": "exec_command", "arguments": json.dumps({"cmd": command})}
        self.reply = stream(start, {"type": "response.output_item.done", "output_index": 0, "item": item},
                            {"type": "response.completed", "response": {"id": f"r{count}", "usage": usage}})

    def getresponse(self):
        return self.reply

    def close(self):
        pass


http.client.HTTPSConnection = Upstream
bridge.RETRY_DELAYS = (0.1, 0.1, 0.1)
bridge.gateway()
