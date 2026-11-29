import { useEffect, useRef, type MutableRefObject, type RefObject } from "react";
import { ChatPanel } from "./ChatPanel";
import { Icon } from "./Icon";
import type { Crack } from "../types";

interface Props {
  inspectionId: string;
  crack: Crack | null;
  open: boolean;
  onClose: () => void;
  triggerRef: RefObject<HTMLButtonElement>;
  closeButtonRef: MutableRefObject<HTMLButtonElement | null>;
}

export function ChatDrawer({ inspectionId, crack, open, onClose, triggerRef, closeButtonRef }: Props) {
  const wasOpen = useRef(false);

  useEffect(() => {
    if (!open) {
      if (wasOpen.current) triggerRef.current?.focus();
      wasOpen.current = false;
      return;
    }

    wasOpen.current = true;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => {
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, [open, onClose, triggerRef]);

  return (
    <aside
      className={`chat-drawer${open ? " is-open" : ""}`}
      id="chat-drawer"
      role="dialog"
      aria-modal="false"
      aria-labelledby="chat-drawer-title"
      aria-hidden={!open}
    >
      <header className="drawer-header">
        <div>
          <h2 id="chat-drawer-title">Ask AI</h2>
        </div>
        <button
          key={open ? "open" : "closed"}
          id="chat-drawer-close"
          ref={closeButtonRef}
          autoFocus={open}
          className="icon-button"
          type="button"
          onClick={onClose}
          aria-label="Close assistant"
          tabIndex={open ? 0 : -1}
        >
          <Icon name="close" />
        </button>
      </header>
      <div className="drawer-content">
        <ChatPanel inspectionId={inspectionId} crack={crack} />
      </div>
    </aside>
  );
}
