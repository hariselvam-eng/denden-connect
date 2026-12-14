import type { Message } from "../types/chat";
import { api } from "../../../lib/api";

export type ConversationSocketEvent =
  | { type: "connected"; conversation_id?: string }
  | { type: "message.created"; data: Message; event_id?: string }
  | { type: "message.sync"; messages: Message[] }
  | { type: "sync.complete"; conversation_id?: string }
  | { type: string; [key: string]: unknown };

export function createConversationSocket(
  conversationId: string,
  accessToken: string,
  onEvent: (event: ConversationSocketEvent) => void,
  onStatus?: (status: "connecting" | "connected" | "disconnected") => void,
) {
  let socket: WebSocket | null = null;
  let stopped = false;
  let retryTimer: number | undefined;
  let retryCount = 0;

  const base = api.defaults.baseURL;
  if (!base) {
    throw new Error("VITE_API_BASE_URL is not configured");
  }

  const url = new URL(base, window.location.origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.pathname =
    url.pathname.replace(/\/+$/, "") +
    `/ws/conversations/${encodeURIComponent(conversationId)}`;
  url.search = "";
  url.hash = "";

  const connect = () => {
    if (stopped) return;

    onStatus?.("connecting");
    socket = new WebSocket(url.toString());

    socket.onopen = () => {
      retryCount = 0;
      socket?.send(
        JSON.stringify({
          type: "authenticate",
          access_token: accessToken,
        }),
      );
    };

    socket.onmessage = (event) => {
      try {
        const parsed = JSON.parse(event.data) as ConversationSocketEvent;
        if (parsed.type === "connected") {
          onStatus?.("connected");
        }
        onEvent(parsed);
      } catch {
        // Ignore malformed frames; keep the socket alive.
      }
    };

    socket.onerror = () => {
      // onclose performs reconnect; avoid duplicate reconnect timers.
    };

    socket.onclose = () => {
      onStatus?.("disconnected");
      if (stopped) return;

      const delay = Math.min(1000 * 2 ** retryCount, 15000);
      retryCount += 1;
      retryTimer = window.setTimeout(connect, delay);
    };
  };

  connect();

  return {
    close() {
      stopped = true;
      if (retryTimer !== undefined) {
        window.clearTimeout(retryTimer);
      }
      socket?.close();
      socket = null;
    },
  };
}
