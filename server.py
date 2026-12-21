import json
import math
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
HTML_FILE = ROOT / "Interview_Prep_Plan.html"
ENV_FILE = ROOT / ".env"
REDIS_KEY = "interview-prep-plan:progress:v1"


def load_env_file():
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("export "):
            stripped = stripped[7:].lstrip()
        if "=" not in stripped:
            continue
        name, value = stripped.split("=", 1)
        name = name.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].rstrip()
        os.environ.setdefault(name, value)


load_env_file()
REDIS_URL = os.environ.get("UPSTASH_REDIS_REST_URL") or os.environ.get("REDIS_URL")
REDIS_TOKEN = os.environ.get("UPSTASH_REDIS_REST_TOKEN") or os.environ.get("REDIS_TOKEN")
PORT = int(os.environ.get("PORT", "3000"))
HOST = os.environ.get("HOST", "127.0.0.1")


class ApiError(Exception):
    def __init__(self, message, status=500):
        super().__init__(message)
        self.status = status


def redis_command(command):
    if not REDIS_URL or not REDIS_TOKEN:
        raise ApiError(
            "Add UPSTASH_REDIS_REST_URL and UPSTASH_REDIS_REST_TOKEN to .env", 503
        )
    if not REDIS_URL.lower().startswith("https://"):
        raise ApiError("Use the Upstash REST URL and REST token", 503)

    body = json.dumps(command, separators=(",", ":")).encode("utf-8")
    request = Request(
        REDIS_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {REDIS_TOKEN}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=10) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError):
        raise ApiError("Upstash request failed", 502) from None
    if not isinstance(result, dict) or result.get("error"):
        raise ApiError("Upstash rejected the Redis command", 502)
    return result.get("result")


class RequestHandler(BaseHTTPRequestHandler):
    server_version = "InterviewPrepPlan/1.0"

    def log_message(self, fmt, *args):
        # Keep request logs useful without ever printing credentials.
        super().log_message(fmt, *args)

    def send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, error):
        self.send_json(getattr(error, "status", 500), {"error": str(error)})

    def do_GET(self):
        if self.path == "/api/progress":
            try:
                saved = redis_command(["GET", REDIS_KEY])
                progress = {}
                if saved:
                    parsed = json.loads(saved)
                    if isinstance(parsed, dict):
                        progress = parsed
                self.send_json(200, {"progress": progress})
            except json.JSONDecodeError:
                self.send_error_json(ApiError("Saved progress in Redis is invalid", 502))
            except ApiError as error:
                self.send_error_json(error)
            return

        if self.path in ("/", "/Interview_Prep_Plan.html"):
            try:
                body = HTML_FILE.read_bytes()
            except OSError:
                self.send_error_json(ApiError("Could not read the plan HTML", 500))
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_json(404, {"error": "Not found"})

    def do_PUT(self):
        if self.path != "/api/progress":
            self.send_json(404, {"error": "Not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 1024 * 1024:
                raise ApiError("Request body is too large", 413)
            submitted = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(submitted, dict):
                raise ApiError("Progress must be a JSON object", 400)
            progress = {}
            for key, value in submitted.items():
                try:
                    state = float(value)
                except (TypeError, ValueError):
                    continue
                if len(key) <= 200 and math.isfinite(state) and state:
                    progress[key] = int(state) if state.is_integer() else state
            redis_command(["SET", REDIS_KEY, json.dumps(progress, separators=(",", ":"))])
            self.send_json(200, {"ok": True})
        except json.JSONDecodeError:
            self.send_error_json(ApiError("Invalid JSON", 400))
        except (UnicodeDecodeError, ValueError):
            self.send_error_json(ApiError("Invalid request", 400))
        except ApiError as error:
            self.send_error_json(error)


if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), RequestHandler)
    print(f"Interview prep plan: http://localhost:{PORT}", flush=True)
    if not REDIS_URL or not REDIS_TOKEN:
        print(
            "Upstash sync is not configured. Add UPSTASH_REDIS_REST_URL and "
            "UPSTASH_REDIS_REST_TOKEN to .env.",
            flush=True,
        )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.", flush=True)
    finally:
        server.server_close()
