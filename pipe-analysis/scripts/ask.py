"""Ask the running `serve` a question about one defect (or the whole run) and print the streamed answer.

Usage (server must be running: python -m pipe_analysis serve --out out/demo/run_B):
    python scripts/ask.py D-002 "Look at the photo. Is it really a crack?"
    python scripts/ask.py D-002 "And what if the threshold were 130°?" --conv c-1234abcd
    python scripts/ask.py run "What is the worst defect?"
"""

import argparse
import json
import sys
import urllib.error
import urllib.request


def main() -> int:
    p = argparse.ArgumentParser(description="chat with the pipe-analysis AI")
    p.add_argument("target", help="defect id like D-002, or 'run' for the whole pipe")
    p.add_argument("question")
    p.add_argument("--conv", help="conversation_id from a previous answer (to continue it)")
    p.add_argument("--url", default="http://localhost:8765")
    a = p.parse_args()

    scope = "run" if a.target == "run" else f"defect:{a.target}"
    body = json.dumps({"scope": scope, "message": a.question, "conversation_id": a.conv}).encode()
    req = urllib.request.Request(a.url + "/api/chat", data=body, headers={"Content-Type": "application/json"})
    try:
        resp = urllib.request.urlopen(req, timeout=300)
    except urllib.error.HTTPError as e:
        print("ERROR:", e.code, e.read().decode())
        return 1
    except urllib.error.URLError as e:
        print("ERROR: server not reachable — is `python -m pipe_analysis serve ...` running?", e.reason)
        return 1

    ev = None
    for raw in resp:
        line = raw.decode().rstrip("\n")
        if line.startswith("event: "):
            ev = line[7:]
            continue
        if not line.startswith("data: "):
            continue
        d = json.loads(line[6:])
        if ev == "text":
            print(d["delta"], end="", flush=True)
        elif ev == "tool_call":
            print(f"[looking up: {d['name']} {json.dumps(d['input'], ensure_ascii=False)}]", flush=True)
        elif ev == "tool_result" and not d["ok"]:
            print(f"[failed: {d['summary']}]", flush=True)
        elif ev == "frame":
            print(f"[image: {a.url}{d['url']}]", flush=True)
        elif ev == "error":
            print("ERROR:", d["message"])
        elif ev == "done":
            print(f"\n\n(to continue: --conv {d['conversation_id']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
