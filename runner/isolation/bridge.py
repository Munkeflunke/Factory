"""Separate processes in separate containers. Only the gateway reads the key."""
import http.client
import json
import os
import socket
import socketserver
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SOCKET = "/channel/responses.sock"
MAX_BODY = 4 * 1024 * 1024
MAX_REPLY = 16 * 1024 * 1024


class UnixHTTP(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(180)
        self.sock.connect(SOCKET)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        if self.path != "/v1/responses":
            return self.send_error(404)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY or self.headers.get("Content-Encoding", "identity") != "identity":
                return self.send_error(413)
            data = self.rfile.read(size)
            headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
            if isinstance(self.server, socketserver.UnixStreamServer):
                request = json.loads(data)
                if self.server.remaining <= 0 or request.get("model") != self.server.model:
                    return self.send_error(403)
                if any(t.get("type") not in {"function", "custom", "namespace"}
                       for t in request.get("tools", [])):
                    return self.send_error(400)
                allowed = {"input", "instructions", "tools", "tool_choice", "reasoning", "text",
                           "include", "parallel_tool_calls", "model"}
                body = {k:v for k,v in request.items() if k in allowed}
                body.update(store=False, stream=True, max_output_tokens=4096)
                data = json.dumps(body).encode()
                self.server.remaining -= 1
                headers["Authorization"] = "Bearer " + self.server.key
                conn = http.client.HTTPSConnection("api.openai.com", timeout=150)
            else:
                conn = UnixHTTP("localhost")
            try:
                conn.request("POST", "/v1/responses", data, headers)
                result = conn.getresponse()
                if result.status != 200:
                    return self.send_error(result.status)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                left = MAX_REPLY
                while left > 0 and (part := result.read1(min(65536, left))):
                    self.wfile.write(part)
                    left -= len(part)
            finally:
                conn.close()
        except (ValueError, AttributeError, TypeError, OSError, http.client.HTTPException):
            self.send_error(502)


def gateway():
    key = sys.stdin.readline().strip()
    if not key:
        raise SystemExit("Missing gateway key")
    with socketserver.UnixStreamServer(SOCKET, Handler) as server:
        os.chmod(SOCKET, 0o666)
        os.setgroups([])
        os.setgid(65534)
        os.setuid(65534)
        server.key = key
        server.model = sys.argv[2]
        server.remaining = int(sys.argv[3])
        server.serve_forever()


def agent():
    import subprocess
    import threading

    for _ in range(100):
        if Path(SOCKET).is_socket():
            break
        time.sleep(0.1)
    else:
        raise SystemExit("Gateway unavailable")
    home = Path(os.environ["CODEX_HOME"])
    home.mkdir(mode=0o700, exist_ok=True)
    (home / "config.toml").write_text(
        'model_provider = "factory"\n'
        'web_search = "disabled"\n'
        '[model_providers.factory]\n'
        'name = "Factory"\n'
        'base_url = "http://127.0.0.1:7777/v1"\n'
        'wire_api = "responses"\n'
        'supports_websockets = false\n'
        'request_max_retries = 0\n'
        'stream_max_retries = 0\n'
    )
    with HTTPServer(("127.0.0.1", 7777), Handler) as relay:
        threading.Thread(target=relay.serve_forever, daemon=True).start()
        result = subprocess.run([
            "codex", "exec", "--ephemeral", "--skip-git-repo-check",
            "--sandbox", "danger-full-access", "--model", sys.argv[2],
            "--output-last-message", "/tmp/final", "-"
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode:
            raise SystemExit(f"Codex failed with exit {result.returncode}")
        with open("/tmp/final", "rb") as stream:
            sys.stdout.buffer.write(stream.read(65536))


if __name__ == "__main__":
    {"gateway": gateway, "agent": agent}[sys.argv[1]]()
