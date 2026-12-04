// Zustand wrapper around the chat reducer, plus the current session id.
import { create } from "zustand";
import type { TurnEvent } from "@/lib/events";
import { addUserMessage, applyEvent, initialChatState, type ChatState } from "@/store/chatReducer";

interface ChatStore extends ChatState {
  sessionId: string | null;
  setSessionId: (id: string) => void;
  userMessage: (text: string, mode: "chat" | "voice") => void;
  handleEvent: (event: TurnEvent) => void;
  clearError: () => void;
}

export const useChatStore = create<ChatStore>()((set) => ({
  ...initialChatState,
  sessionId: null,
  setSessionId: (id) => set({ sessionId: id }),
  userMessage: (text, mode) => set((s) => addUserMessage(s, text, mode)),
  handleEvent: (event) => set((s) => applyEvent(s, event)),
  clearError: () => set({ error: null }),
}));
