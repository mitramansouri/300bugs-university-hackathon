"""Ask the running `serve` a question about one defect (or the whole run) and print the streamed answer.

Usage (server must be running: python -m pipe_analysis ui-demo   or   ... serve --out out/demo/run_B):
    python scripts/ask.py D-002 "Look at the photo. Is it really a crack?"
    python scripts/ask.py D-002 "And what if the threshold were 130°?" --conv c-1234abcd
    python scripts/ask.py run "What is the worst defect?"
"""

import argparse
import json
import sys
import urllib.error
import urllib.request

BASE = "http://localhost:8765"


class ServerError(Exception):
    pass


def chat(question: str, target: str = "run", conv: str | None = None, url: str = BASE, echo: bool = True,
         record: list | None = None) -> str | None:
    """Send one chat message, print the stream as it arrives, return the conversation_id.
    `record` (optional) collects the raw SSE text for saving a transcript."""
    scope = "run" if target == "run" else f"defect:{target}"
    body = json.dumps({"scope": scope, "message": question, "conversation_id": conv}).encode()
    req = urllib.request.Request(url + "/api/chat", data=body, headers={"Content-Type": "application/json"})
    try:
        resp = urllib.request.urlopen(req, timeout=300)
    except urllib.error.HTTPError as e:
        raise ServerError(f"{e.code} {e.read().decode()}") from e
    except urllib.error.URLError as e:
        raise ServerError(f"server not reachable at {url} — is `python -m pipe_analysis ui-demo` "
                          f"(or serve) running? ({e.reason})") from e
    ev, conv_id = None, None
    out = print if echo else (lambda *a, **k: None)
    for raw in resp:
        line = raw.decode().rstrip("\n")
        if record is not None:
            record.append(line)
        if line.startswith("event: "):
            ev = line[7:]
            continue
        if not line.startswith("data: "):
            continue
        d = json.loads(line[6:])
        if ev == "text":
            out(d["delta"], end="", flush=True)
        elif ev == "tool_call":
            out(f"[looking up: {d['name']} {json.dumps(d['input'], ensure_ascii=False)}]", flush=True)
        elif ev == "tool_result" and not d["ok"]:
            out(f"[failed: {d['summary']}]", flush=True)
        elif ev == "frame":
            out(f"[image: {url}{d['url']}]", flush=True)
        elif ev == "error":
            out("ERROR:", d["message"])
        elif ev == "done":
            conv_id = d["conversation_id"]
            out(f"\n\n(to continue: --conv {conv_id})")
    return conv_id


def main() -> int:
    p = argparse.ArgumentParser(description="chat with the pipe-analysis AI")
    p.add_argument("target", help="defect id like D-002, or 'run' for the whole pipe")
    p.add_argument("question")
    p.add_argument("--conv", help="conversation_id from a previous answer (to continue it)")
    p.add_argument("--url", default=BASE)
    a = p.parse_args()
    try:
        chat(a.question, a.target, a.conv, a.url)
    except ServerError as e:
        print("ERROR:", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
