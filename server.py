import json
import math
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import FastAPI, HTTPException, Request as FastAPIRequest
from fastapi.responses import FileResponse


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
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].rstrip()
        os.environ.setdefault(name, value)


load_env_file()
REDIS_URL = os.environ.get("UPSTASH_REDIS_REST_URL") or os.environ.get("REDIS_URL")
REDIS_TOKEN = os.environ.get("UPSTASH_REDIS_REST_TOKEN") or os.environ.get("REDIS_TOKEN")
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "3000"))

app = FastAPI(title="Interview Prep Plan")


class ApiError(Exception):
    def __init__(self, message, status=500):
        super().__init__(message)
        self.status = status


def redis_command(command):
    if not REDIS_URL or not REDIS_TOKEN:
        raise ApiError(
            "Add UPSTASH_REDIS_REST_URL and UPSTASH_REDIS_REST_TOKEN to the server environment",
            503,
        )
    if not REDIS_URL.lower().startswith("https://"):
        raise ApiError("Use the Upstash REST URL and REST token", 503)

    request = Request(
        REDIS_URL,
        data=json.dumps(command, separators=(",", ":")).encode("utf-8"),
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


@app.get("/")
@app.get("/Interview_Prep_Plan.html")
def get_plan():
    if not HTML_FILE.is_file():
        raise HTTPException(status_code=404, detail="Plan HTML was not found")
    return FileResponse(HTML_FILE, media_type="text/html")


@app.get("/api/progress")
def get_progress():
    try:
        saved = redis_command(["GET", REDIS_KEY])
        progress = {}
        if saved:
            parsed = json.loads(saved)
            if isinstance(parsed, dict):
                progress = parsed
        return {"progress": progress}
    except json.JSONDecodeError:
        raise HTTPException(status_code=502, detail="Saved progress in Redis is invalid") from None
    except ApiError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None


@app.put("/api/progress")
async def put_progress(request: FastAPIRequest):
    raw_body = await request.body()
    if len(raw_body) > 1024 * 1024:
        raise HTTPException(status_code=413, detail="Request body is too large")
    try:
        submitted = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Invalid JSON") from None
    if not isinstance(submitted, dict):
        raise HTTPException(status_code=400, detail="Progress must be a JSON object")

    progress = {}
    for key, value in submitted.items():
        try:
            state = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if len(key) <= 200 and math.isfinite(state) and state:
            progress[key] = int(state) if state.is_integer() else state
    try:
        redis_command(["SET", REDIS_KEY, json.dumps(progress, separators=(",", ":"))])
    except ApiError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=HOST, port=PORT)
