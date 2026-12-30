"""Collect proposed click coordinates with Codex CLI. No clicks are executed."""
import argparse
import base64
import concurrent.futures
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import threading

ROOT = Path(__file__).resolve().parent
SETTINGS = ['model_provider="openai"', 'web_search="disabled"']
SETTINGS.extend("features." + name + "=false" for name in (
    "shell_tool", "apps", "plugins", "hooks", "multi_agent", "goals",
    "memories", "view_image", "image_generation", "sleep_tool",
))
SETTINGS.extend(["skills.include_instructions=false", "include_permissions_instructions=false",
                 "tools.experimental_request_user_input.enabled=false", "notify=[]"])
COMMAND = ["codex", "app-server"] + [part for option in SETTINGS for part in ("-c", option)]


class Client:
    def __init__(self, cwd):
        self.cwd = cwd
        self.seq = 0
        env = {k: os.environ[k] for k in ("HOME", "PATH", "LANG", "USER", "CODEX_HOME")
               if k in os.environ}
        self.process = subprocess.Popen(
            COMMAND, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, cwd=cwd, env=env, text=True,
        )
        try:
            self.call("initialize", {
                "clientInfo": {"name": "test_desktop", "title": "Desktop test", "version": "1.0"},
                "capabilities": {"experimentalApi": True},
            })
            self.send({"method": "initialized", "params": {}})
        except Exception:
            self.close()
            raise

    def send(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def read(self):
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("Codex CLI disconnected")
        return json.loads(line)

    def call(self, method, params):
        self.seq += 1
        self.send({"id": self.seq, "method": method, "params": params})
        while True:
            event = self.read()
            if "method" in event and "id" in event:
                raise RuntimeError("Unexpected server request " + event["method"])
            if event.get("id") == self.seq and "method" not in event:
                if "error" in event:
                    raise RuntimeError(method + " failed: " + str(event["error"])[:180])
                return event["result"]

    def trial(self, job, tool):
        path = (ROOT / "assets" / (job["image"] + ".png")).resolve()
        if path.parent != ROOT / "assets":
            raise ValueError("Invalid image path")
        image = path.read_bytes()
        if hashlib.sha256(image).hexdigest() != job["sha256"]:
            raise ValueError("Image hash mismatch")
        frame = "data:image/png;base64," + base64.b64encode(image).decode()
        thread = self.call("thread/start", dict(
            model=job["model"], modelProvider="openai", cwd=self.cwd,
            ephemeral=True, sandbox="read-only", approvalPolicy="never", environments=[],
            developerInstructions="", baseInstructions=job["system"], dynamicTools=[tool],
        ))
        if thread.get("model") != job["model"]:
            raise RuntimeError("Unexpected model selected")
        tid = thread["thread"]["id"]
        turn = self.call("turn/start", dict(
            threadId=tid, effort=job["effort"], serviceTierForTurn="default",
            input=[dict(type="image", url=frame),
                   dict(type="text", text=job["prompt"], text_elements=[])],
        ))["turn"]["id"]
        while True:
            event = self.read()
            method, params = event.get("method"), event.get("params", {})
            if "id" in event and method:
                if (method != "item/tool/call" or params["threadId"] != tid
                        or params["tool"] != "click"):
                    raise RuntimeError("Unexpected tool request")
                args = params["arguments"]
                x, y = args.get("x"), args.get("y")
                self.call("turn/interrupt", dict(threadId=tid, turnId=turn))
                if not all(type(k) in (int, float) and math.isfinite(k) for k in (x, y)):
                    return {"outcome": "malformed"}
                return {"outcome": "point", "x": x, "y": y}
            if method == "turn/completed" and params.get("threadId") == tid:
                if params["turn"]["status"] == "completed":
                    return {"outcome": "no click"}
                raise RuntimeError(str(params["turn"].get("error"))[:180])

    def close(self):
        self.process.terminate()
        try:
            self.process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()


def collect(plan, model, out):
    tool = plan["tool"]
    if tool["name"] != "click":
        raise ValueError("Only the click proposal tool is supported")
    jobs = [{**job, "model": model} for job in plan["jobs"]]
    seen = set()
    if out.exists():
        for row in map(json.loads, out.read_text().splitlines()):
            match = next(job for job in jobs if row["id"] == job["id"])
            if any(row[k] != v for k, v in match.items()) or row["id"] in seen:
                raise ValueError("Existing run does not match the plan")
            seen.add(row["id"])
    lock = threading.Lock()

    def worker(queue):
        if not queue:
            return
        with tempfile.TemporaryDirectory() as cwd:
            client = Client(cwd)
            try:
                for job in queue:
                    result = client.trial(job, tool)
                    with lock:
                        with out.open("a") as f:
                            f.write(json.dumps({**job, **result}) + "\n")
                        print(job["id"], job["mode"], result, flush=True)
            finally:
                client.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        queues = [[j for j in jobs[k::3] if j["id"] not in seen] for k in range(3)]
        list(pool.map(worker, queues))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True,
                        help="Send 111 image requests using your Codex account")
    parser.add_argument("--model", required=True)
    parser.add_argument("--out", required=True, type=Path, help="New or resumable run directory")
    options = parser.parse_args()
    options.out.mkdir(parents=True, exist_ok=True)
    for prefix in ("", "hi-"):
        collect(json.loads((ROOT / (prefix + "plan.json")).read_text()),
                options.model, options.out / (prefix + "data.jsonl"))
