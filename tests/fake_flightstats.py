"""A stand-in for the flightstats ingest endpoint that records what it receives."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeFlightstats:
    """Records each POST as {"headers", "body"}. Answers with `statuses` in turn, then 200."""

    def __init__(self, statuses=()):
        self.requests = []
        self.statuses = list(statuses)
        self.lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                with fake.lock:
                    fake.requests.append({"headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
                    status = fake.statuses.pop(0) if fake.statuses else 200
                reply = {"accepted": [r["id"] for r in body["runs"]], "duplicate": [], "rejected": []}
                data = json.dumps(reply if status == 200 else {"error": "nope"}).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/api/v1/ingest"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def runs(self):
        """[(device, headers, run)] for every run received so far."""
        with self.lock:
            return [(r["body"]["device"], r["headers"], run) for r in self.requests for run in r["body"]["runs"]]

    def wait_for_runs(self, count, timeout=5):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if len(self.runs()) >= count:
                return self.runs()
            time.sleep(0.02)
        raise AssertionError(f"expected {count} runs, got {self.runs()}")

    def clear(self):
        with self.lock:
            self.requests.clear()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
