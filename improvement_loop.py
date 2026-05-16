"""
Self-improvement loop (Part 5).

Every INTERVAL_MINUTES, an agent:
  1. lists project files,
  2. reads a couple,
  3. appends one concrete suggestion to IMPROVEMENT_NOTES.md.

Stop with Ctrl-C, or delete the LOOP_RUNNING.flag file from another terminal.

Run:
  ANTHROPIC_API_KEY=sk-ant-... python improvement_loop.py
  ANTHROPIC_API_KEY=sk-ant-... python improvement_loop.py --interval 15 --max 4
"""
import argparse
import datetime
import os
import pathlib
import sys
import time

from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()

MODEL = "claude-haiku-4-5-20251001"
PROJECT_ROOT = pathlib.Path(__file__).resolve().parent
NOTES_FILE = PROJECT_ROOT / "IMPROVEMENT_NOTES.md"
FLAG_FILE = PROJECT_ROOT / "LOOP_RUNNING.flag"


def list_project_files() -> str:
    skip = {".ipynb_checkpoints", "__pycache__", ".git", "memory", ".venv", "venv"}
    out = []
    for p in PROJECT_ROOT.rglob("*"):
        if any(part in skip for part in p.parts):
            continue
        if p.is_file() and p.stat().st_size < 50_000:
            out.append(str(p.relative_to(PROJECT_ROOT)))
    return "\n".join(out)


def read_project_file(rel_path: str) -> str:
    p = (PROJECT_ROOT / rel_path).resolve()
    if not str(p).startswith(str(PROJECT_ROOT)):
        return "error: path outside project"
    if not p.is_file():
        return "error: not a file"
    return p.read_text(errors="replace")[:8000]


def append_improvement_note(note: str) -> str:
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    with NOTES_FILE.open("a") as f:
        f.write(f"\n## {stamp}\n{note}\n")
    return f"appended to {NOTES_FILE.name}"


TOOLS = [
    {"name": "list_project_files", "description": "List all project files (relative paths).",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "read_project_file", "description": "Read a single project file by relative path.",
     "input_schema": {"type": "object", "properties": {"rel_path": {"type": "string"}}, "required": ["rel_path"]}},
    {"name": "append_improvement_note", "description": "Append one concrete improvement suggestion (1-3 sentences).",
     "input_schema": {"type": "object", "properties": {"note": {"type": "string"}}, "required": ["note"]}},
]

TOOL_FNS = {
    "list_project_files": lambda: list_project_files(),
    "read_project_file": lambda rel_path: read_project_file(rel_path),
    "append_improvement_note": lambda note: append_improvement_note(note),
}


def one_iteration(client: Anthropic) -> None:
    messages = [{"role": "user", "content": (
        "You are a project reviewer. Use the tools to (a) list files, (b) read 1-2 that look most relevant, "
        "(c) call append_improvement_note exactly once with a single concrete suggestion. Then stop."
    )}]
    for _ in range(8):
        resp = client.messages.create(model=MODEL, max_tokens=1024, tools=TOOLS, messages=messages)
        tool_uses = [b for b in resp.content if getattr(b, "type", None) == "tool_use"]
        if resp.stop_reason == "end_turn" or not tool_uses:
            return
        messages.append({"role": "assistant", "content": resp.content})
        results = []
        for tu in tool_uses:
            try:
                out = TOOL_FNS[tu.name](**tu.input)
            except Exception as e:
                out = f"error: {e}"
            results.append({"type": "tool_result", "tool_use_id": tu.id, "content": str(out)[:4000]})
        messages.append({"role": "user", "content": results})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--interval", type=float, default=15, help="minutes between iterations (default: 15)")
    parser.add_argument("--max", type=int, default=0, help="max iterations (0 = infinite)")
    args = parser.parse_args()

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY is not set.", file=sys.stderr)
        return 1

    client = Anthropic()
    FLAG_FILE.write_text("running\n")
    print(f"Loop started. Interval: {args.interval} min. Stop with Ctrl-C or `rm {FLAG_FILE.name}`.")

    n = 0
    try:
        while True:
            n += 1
            print(f"\n[{datetime.datetime.now().isoformat(timespec='seconds')}] iteration {n}")
            one_iteration(client)
            if args.max and n >= args.max:
                print(f"Reached max iterations ({args.max}). Stopping.")
                break
            if not FLAG_FILE.exists():
                print("Flag file removed. Stopping.")
                break
            time.sleep(args.interval * 60)
    except KeyboardInterrupt:
        print("\nStopped by Ctrl-C.")
    finally:
        FLAG_FILE.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
