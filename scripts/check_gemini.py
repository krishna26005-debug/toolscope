"""Verify the Gemini integration WITHOUT exposing the key.

  python scripts/check_gemini.py            # step 1: key present? list models that support generateContent (no generation)
  python scripts/check_gemini.py --smoke    # step 2: ONE small agent run (typically 2-3 live requests) proving tool calls work
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from toolscope.providers.base import ProviderError  # noqa: E402
from toolscope.providers.gemini import UsageTracker  # noqa: E402
from toolscope.utils.config import ROOT, get_settings  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--smoke", action="store_true")
ap.add_argument("--list-limit", type=int, default=40)
a = ap.parse_args()
s = get_settings()

SETUP = """
Gemini is not configured. Windows setup (PowerShell, from the project root):
  Copy-Item .env.example .env
  notepad .env          # set GEMINI_API_KEY=<your key>  and  GEMINI_MODEL=<a model name>
Then run:  python scripts/check_gemini.py     (lists the model names your key can use)
Pick one, put it in GEMINI_MODEL, then:  python scripts/check_gemini.py --smoke
Never paste the key into chat or commit .env (it is gitignored)."""

key_set = bool(s.gemini_api_key and s.gemini_api_key.get_secret_value() not in ("", "your_key_here"))
print(f"GEMINI_API_KEY set: {key_set}  |  GEMINI_MODEL: {s.gemini_model or '(unset)'}  |  local calls made today: {UsageTracker().calls_today()} / cap {s.gemini_max_calls_per_day}")
if not key_set:
    print(SETUP)
    sys.exit(2)

from google import genai  # noqa: E402

client = genai.Client(api_key=s.gemini_api_key.get_secret_value())
try:
    models = [m for m in client.models.list() if "generateContent" in (getattr(m, "supported_actions", None) or ["generateContent"])]
except Exception as exc:  # noqa: BLE001
    from toolscope.providers.gemini import classify_error
    e = classify_error(getattr(exc, "code", None), f"{type(exc).__name__}: {exc}")
    print(f"AUTH/LIST FAILED [{e.code}]: {e.message}")
    sys.exit(1)
print(f"Authentication OK. {len(models)} models support generateContent. First {a.list_limit}:")
for m in models[: a.list_limit]:
    print("  ", m.name.removeprefix("models/"))
if not s.gemini_model:
    print("\nSet GEMINI_MODEL in .env to one of the names above, then rerun with --smoke.")
    sys.exit(0)
if not a.smoke:
    sys.exit(0)

from toolscope.service import RunService  # noqa: E402
from toolscope.storage.db import make_repo  # noqa: E402

before = UsageTracker().calls_today()
svc = RunService(make_repo(), s)
out = {"timestamp": datetime.now(timezone.utc).isoformat(), "model": s.gemini_model, "task": "What's the status of order 1043?", "kind": "LIVE Gemini smoke test"}
try:
    row = svc.start_run(out["task"], "enhanced", "gemini")
except ProviderError as pe:
    out.update(result="provider_error", code=pe.code, message=pe.message)
else:
    ev = row["trace"]["events"]
    calls = [e["data"] for e in ev if e["type"] == "tool_call"]
    results = [e["data"] for e in ev if e["type"] == "tool_result"]
    llm = [e["data"] for e in ev if e["type"] == "llm_call"]
    out.update(result="ok" if row["outcome"] != "error" else "agent_error", outcome=row["outcome"], final_text=row["state"]["final_text"],
               structured_tool_calls=[{"tool": c["tool"], "args": c["args"]} for c in calls],
               all_calls_schema_valid=all(r["validation_ok"] for r in results) if results else None,
               llm_requests_in_run=len(llm), tokens={"input": sum(l["usage"]["input_tokens"] or 0 for l in llm), "output": sum(l["usage"]["output_tokens"] or 0 for l in llm)},
               error=row["state"].get("error"))
out["live_requests_logged_this_check"] = UsageTracker().calls_today() - before
print(json.dumps(out, indent=2))
p = ROOT / "reports" / "live_smoke_result.json"
p.write_text(json.dumps(out, indent=2), encoding="utf-8")
print(f"saved {p.relative_to(ROOT)}")
