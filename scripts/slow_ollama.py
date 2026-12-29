"""
A stand-in for Ollama that answers after a delay, to rehearse a slow or overloaded LLM
(docs/PHASE17_DEPLOY_VERIFICATION.md). No model runs and nothing is sent anywhere.

    python3 scripts/slow_ollama.py --delay 3
    LLM_BASE_URL=http://localhost:11435 make run      # in another terminal
"""

import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPLY = {"reply_text": "연습용 답변이에요.", "actions": []}


def serve(delay: float, port: int = 0) -> ThreadingHTTPServer:
    """A server on localhost; the caller runs serve_forever(). `calls` counts the requests."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.server.calls += 1
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            time.sleep(delay)
            # One message in a single line, which is also a complete streamed answer.
            body = json.dumps({"message": {"content": json.dumps(REPLY)}, "done": True}).encode()
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except ConnectionError:
                pass  # the API gave up at its 1.2 s limit

        def log_message(self, *args):
            pass  # the request holds the utterance

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.calls = 0
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--delay", type=float, default=3.0, help="seconds (default: 3)")
    parser.add_argument("--port", type=int, default=11435)
    args = parser.parse_args()
    with serve(args.delay, args.port) as httpd:
        print(f"http://localhost:{args.port} answers after {args.delay} s; stop with Ctrl-C")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
