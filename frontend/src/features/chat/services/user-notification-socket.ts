
import { api } from "../../../lib/api";

export type UserNotificationEvent = {
  type: string;
  conversation_id?: string;
  event_id?: string;
  data?: unknown;
  [key: string]: unknown;
};

export function createUserNotificationSocket(
  accessToken: string,
  onEvent: (event: UserNotificationEvent) => void,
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
    "/ws/inbox";
  url.search = "";
  url.hash = "";

  const connect = () => {
    if (stopped) return;

    onStatus?.("connecting");
    socket = new WebSocket(url.toString());

    socket.onopen = () => {
      socket?.send(
        JSON.stringify({
          type: "authenticate",
          access_token: accessToken,
        }),
      );
    };

    socket.onmessage = (event) => {
      try {
        const parsed = JSON.parse(event.data) as UserNotificationEvent;

        if (parsed.type === "connected") {
          retryCount = 0;
          onStatus?.("connected");
        }

        onEvent(parsed);
      } catch {
        // Ignore malformed frames.
      }
    };

    socket.onerror = () => {
      // Reconnection is handled by onclose.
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
