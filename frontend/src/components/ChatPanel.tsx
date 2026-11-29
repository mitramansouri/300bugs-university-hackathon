import { useEffect, useRef, useState } from "react";
import { chat } from "../api/client";
import { Markdown } from "./Markdown";
import { INSPECTION_THREAD, useView } from "../store";
import type { ChatMessage, Crack } from "../types";

interface Props {
  inspectionId: string;
  crack: Crack | null;
}

const NO_MESSAGES: ChatMessage[] = [];
const BASE_CHIPS =["How can this crack be repaired?", "Is this urgent?", "What would a repair cost?"];
const INSPECTION_CHIPS = ["Which part of the pipe is worst?", "What should I do first?", "Do I need an inspector?"];

/** Crack-aware assistant (spec FR-022 – FR-025). Threads live in the browser session only. */
export function ChatPanel({ inspectionId, crack }: Props) {
  const thread = crack?.id ?? INSPECTION_THREAD;
  const messages = useView((s) => s.chatThreads[thread]) ?? NO_MESSAGES;
  const append = useView((s) => s.appendChat);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState(false);
  const log = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [messages.length, pending]);

  const chips = crack
    ? [...BASE_CHIPS, ...(crack.needsReview ? ["Why does this need expert review?"] : [])]
    : INSPECTION_CHIPS;

  async function send(text: string) {
    const content = text.trim();
    if (!content || pending) return;
    const userMsg: ChatMessage = { role: "user", content };
    append(thread, userMsg);
    setInput("");
    setPending(true);
    try {
      // Fallback replies (including "off-topic" declines) are not sent back as history, and neither is
      // the question that got one: a declined request must not ride along with the next question.
      const history = [...messages.filter((m, i) => !m.fallback && !(m.role === "user" && messages[i + 1]?.fallback)), userMsg];
      const firstUser = history.findIndex((m) => m.role === "user");
      const res = await chat(inspectionId, crack?.id ?? null, history.slice(firstUser));
      append(thread, { role: "assistant", content: res.reply, fallback: res.fallback });
    } catch (e) {
      append(thread, { role: "assistant", content: `Sorry, that did not work: ${(e as Error).message}`, fallback: true });
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="card chat">
      <h3>Ask the assistant</h3>
      <p className="muted small">
        {crack ? `About crack ${crack.id} (${crack.distanceM.toFixed(1)} m from the start).` : "About the whole pipe. Select a crack to ask about it."}
      </p>
      <div className="chat-log" aria-live="polite" ref={log}>
        {messages.map((m, i) => (
          <div key={i} className={`msg msg-${m.role}${m.fallback ? " msg-fallback" : ""}`}>
            {m.role === "assistant" ? <Markdown text={m.content} /> : m.content}
          </div>
        ))}
        {pending && <div className="msg msg-assistant msg-pending">Thinking…</div>}
      </div>
      <div className="chips">
        {chips.map((c) => (
          <button key={c} className="chip" disabled={pending} onClick={() => void send(c)}>
            {c}
          </button>
        ))}
      </div>
      <form
        className="chat-input"
        onSubmit={(e) => {
          e.preventDefault();
          void send(input);
        }}
      >
        <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Type a question in your own words…" maxLength={4000} />
        <button className="btn" disabled={pending || !input.trim()}>
          Send
        </button>
      </form>
    </div>
  );
}
