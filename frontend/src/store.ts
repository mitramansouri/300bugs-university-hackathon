import { create } from "zustand";
import type { ChatMessage, InspectionData } from "./types";

/** Chat threads are kept per crack ("inspection" when none is selected) for the browser
 * session only (clarification Q5). */
export const INSPECTION_THREAD = "inspection";

interface ViewState {
  data: InspectionData | null;
  lastInspectionId: string | null;
  chatInspectionId: string | null;
  chatOpen: boolean;
  currentTime: number;
  playing: boolean;
  selectedCrackId: string | null;
  chatThreads: Record<string, ChatMessage[]>;
  setData: (d: InspectionData | null) => void;
  setLastInspectionId: (id: string) => void;
  setChatOpen: (open: boolean) => void;
  setTime: (t: number) => void;
  setPlaying: (p: boolean) => void;
  select: (id: string | null) => void;
  appendChat: (thread: string, m: ChatMessage) => void;
}

export const useView = create<ViewState>((set) => ({
  data: null,
  lastInspectionId: null,
  chatInspectionId: null,
  chatOpen: false,
  currentTime: 0,
  playing: false,
  selectedCrackId: null,
  chatThreads: {},
  setData: (data) =>
    set((state) => ({
      data,
      currentTime: 0,
      playing: false,
      selectedCrackId: null,
      chatInspectionId:
        data && data.inspection.id !== state.chatInspectionId ? data.inspection.id : state.chatInspectionId,
      chatThreads:
        data && data.inspection.id !== state.chatInspectionId ? {} : state.chatThreads,
    })),
  setLastInspectionId: (lastInspectionId) => set({ lastInspectionId }),
  setChatOpen: (chatOpen) => set({ chatOpen }),
  setTime: (currentTime) => set({ currentTime }),
  setPlaying: (playing) => set({ playing }),
  select: (selectedCrackId) => set({ selectedCrackId }),
  appendChat: (thread, m) =>
    set((s) => ({ chatThreads: { ...s.chatThreads, [thread]: [...(s.chatThreads[thread] ?? []), m] } })),
}));
