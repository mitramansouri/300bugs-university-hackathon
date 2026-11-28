"""Run one of the two UI test scenarios (UI_TESTING.md) against the running server.

    python -m pipe_analysis ui-demo          # terminal 1 (keeps running)
    python scripts/scenario.py 1             # terminal 2: D-002, urgent crack
    python scripts/scenario.py 2             # terminal 2: D-003, borderline width
    python scripts/scenario.py 1 --save docs/ui-scenarios/scenario-1.transcript.txt

Shows the photo (path + URL), the rule decision, the stored AI second opinion, then asks the
prepared questions in one conversation, exactly as the UI would.
"""

import argparse
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ask import BASE, ServerError, chat  # noqa: E402

SCENARIOS = {
    1: {
        "title": "Urgent crack: is it real, why urgent, what if the threshold changes",
        "defect": "D-002",
        "questions": [
            "Look at the photo of this defect. Is it really a crack, and why is it urgent?",
            "What would change if the repair threshold were 130°?",
        ],
        "expect": [
            "names D-002 at 7.0 m, 3 o'clock; span 126° ≥ 90° (plan repair), raised one level because it grew "
            "25% since 2025 (101° → 126°); shows the annotated frame; reminds that thresholds are assumptions",
            "what_if: D-002 urgent → plan_repair and pipe urgent → plan_repair; nothing stored",
        ],
    },
    2: {
        "title": "Borderline crack: width just above the threshold, what to check by eye",
        "defect": "D-003",
        "questions": [
            "Look at the photo. The width is only just above the repair threshold — is plan repair justified, "
            "and what should I check by eye?",
            "What if the width repair threshold were 0.035?",
        ],
        "expect": [
            "D-003 at 10.0 m, 7 o'clock, new since 2025; width 0.033 ≥ 0.03 and 3 arms ≥ 3 (both plan repair); "
            "mentions the AI second opinion (agree) and concrete checks on the frame",
            "what_if: width rule no longer fires, but branching (3 arms) still gives plan_repair, so D-003 "
            "stays plan_repair (the AI must report what the tool returns)",
        ],
    },
}


def get_json(url: str):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read())


def main() -> int:
    p = argparse.ArgumentParser(description="run a UI test scenario")
    p.add_argument("n", type=int, choices=sorted(SCENARIOS))
    p.add_argument("--url", default=BASE)
    p.add_argument("--save", help="also write the raw SSE transcript to this file")
    a = p.parse_args()
    sc = SCENARIOS[a.n]
    did = sc["defect"]
    try:
        d = get_json(f"{a.url}/api/defects/{did}")
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: server not reachable at {a.url} — start `python -m pipe_analysis ui-demo` first ({e})")
        return 1

    print(f"=== Scenario {a.n}: {sc['title']} ===\n")
    print(f"Photo (annotated): out/demo/run_B/annotated/{Path(d['best_frame']).stem}.png")
    print(f"           in UI: {a.url}/api/frames/{d['best_frame']}?kind=annotated")
    print(f"Rules:  {d['status'].upper()} — {d['reason']}")
    op = d.get("ai_opinion") or {}
    if op.get("status") == "done":
        sugg = f" → {op['suggested_status']}" if op.get("suggested_status") else ""
        print(f"AI second opinion ({op['label']}, {op['model']}): {op['verdict']}{sugg}")
        for f in op["findings"][:3]:
            print(f"  - {f}")
        print(f"  check: {op['human_checks'][0]}")
    else:
        print(f"AI second opinion: {op.get('status')} ({op.get('status_note')})")

    record = [] if a.save else None
    conv = None
    for i, (q, exp) in enumerate(zip(sc["questions"], sc["expect"]), 1):
        print(f"\n--- Q{i}: {q}\n    (expected: {exp})\n")
        if record is not None:
            record += [f"### Q{i} POST /api/chat",
                       json.dumps({"conversation_id": conv, "scope": f"defect:{did}", "message": q},
                                  ensure_ascii=False), ""]
        try:
            conv = chat(q, did, conv, a.url, record=record)
        except ServerError as e:
            print("ERROR:", e)
            return 1
    if a.save:
        Path(a.save).parent.mkdir(parents=True, exist_ok=True)
        Path(a.save).write_text("\n".join(record) + "\n")
        print(f"\ntranscript saved to {a.save}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
