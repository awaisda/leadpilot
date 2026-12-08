"""Run and configure the local n8n: find it, build its environment, import the five workflows.

n8n holds no email password. Its workflows call LeadPilot's /api/internal/notify, which sends the mail.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FLOWS = ROOT / "n8n" / "workflows"
CREDENTIAL_ID = "lpInternal000001"


def command() -> list[str] | None:
    """N8N_BIN, then the `n8n-local` folder beside the project, then PATH."""
    for script in (os.getenv("N8N_BIN"), ROOT.parent / "n8n-local" / "node_modules" / "n8n" / "bin" / "n8n"):
        if script and Path(script).is_file() and shutil.which("node"):
            return [shutil.which("node"), str(script)]
    found = shutil.which("n8n")
    return [found] if found else None


def environment(settings) -> dict:
    folder = Path(os.getenv("N8N_USER_FOLDER", "data/n8n"))
    folder = folder if folder.is_absolute() else ROOT / folder
    folder.mkdir(parents=True, exist_ok=True)
    port = settings.n8n_base_url.rsplit(":", 1)[-1]
    return {**os.environ, "N8N_USER_FOLDER": str(folder), "N8N_LISTEN_ADDRESS": "127.0.0.1", "N8N_HOST": "127.0.0.1",
            "N8N_PORT": port if port.isdigit() else "5678", "N8N_SECURE_COOKIE": "false", "N8N_DIAGNOSTICS_ENABLED": "false",
            "N8N_VERSION_NOTIFICATIONS_ENABLED": "false", "NODE_FUNCTION_ALLOW_BUILTIN": "crypto", "N8N_RUNNERS_ENABLED": "false",
            "GENERIC_TIMEZONE": os.getenv("GENERIC_TIMEZONE", "Asia/Karachi"), "TZ": os.getenv("TZ", "Asia/Karachi"),
            "EXECUTIONS_DATA_PRUNE": "true", "EXECUTIONS_DATA_MAX_AGE": "168"}


def workflows(settings) -> dict[str, dict]:
    """The committed JSON with this machine's address, webhook path and secret filled in. Never write these into the repo."""
    out = {}
    for f in sorted(FLOWS.glob("W*.json")):
        text = f.read_text(encoding="utf-8").replace("http://127.0.0.1:8000", settings.base_url.rstrip("/"))
        flow = json.loads(text)
        key = f.name[:2]
        flow["id"] = f"lpflow{key.lower()}00000000"
        if key != "W5":
            flow["settings"]["errorWorkflow"] = "lpfloww500000000"
        for node in flow["nodes"]:
            p = node["parameters"]
            if "jsCode" in p:
                p["jsCode"] = p["jsCode"].replace("PASTE_LP_HMAC_SECRET_HERE", settings.hmac_secret)
            if node["type"].endswith(".webhook"):
                p["path"] = node["webhookId"] = settings.n8n_w1_path
            if "httpHeaderAuth" in node.get("credentials", {}):
                node["credentials"]["httpHeaderAuth"]["id"] = CREDENTIAL_ID
        out[key] = flow
    return out


def setup(settings, run: Callable | None = None, flows: dict[str, dict] | None = None) -> list[str]:
    """Import the credential and workflows and switch them on. Stop n8n first. Returns the failed steps."""
    cmd = command()
    if run is None:
        if not cmd:
            return ["n8n is not installed (npm install n8n@2 in a folder named n8n-local beside the project)"]
        env = environment(settings)

        def run(*args):
            p = subprocess.run([*cmd, *args], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
            return p.returncode, p.stdout + p.stderr

    flows = flows or workflows(settings)
    failed = []
    # the temporary folder holds secrets and is removed as soon as n8n has read them
    with tempfile.TemporaryDirectory() as tmp:
        creds = Path(tmp) / "credential.json"
        creds.write_text(json.dumps([{"id": CREDENTIAL_ID, "name": "lp-internal", "type": "httpHeaderAuth",
                                      "data": {"name": "Authorization", "value": f"Bearer {settings.internal_token}"}}]), encoding="utf-8")
        folder = Path(tmp) / "flows"
        folder.mkdir()
        for key, flow in flows.items():
            (folder / f"{key}.json").write_text(json.dumps(flow), encoding="utf-8")
        for step, args in (("credential", ("import:credentials", f"--input={creds}")),
                           ("workflows", ("import:workflow", "--separate", f"--input={folder}"))):
            if run(*args)[0]:
                failed.append(step)
    for key, flow in flows.items():
        if run("publish:workflow", f"--id={flow['id']}")[0]:
            failed.append(f"publish {key}")
    return failed
