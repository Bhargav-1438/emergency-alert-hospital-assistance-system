import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { getStoredToken, setStoredToken } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import type { WsEnvelope } from "../types/api";

type WsListener = (msg: WsEnvelope) => void;

interface WsContextValue {
  connected: boolean;
  lastEvent: WsEnvelope | null;
  subscribe: (listener: WsListener) => () => void;
}

const WsContext = createContext<WsContextValue>({
  connected: false,
  lastEvent: null,
  subscribe: () => () => {},
});

function resolveWsUrl(): string {
  const rawWs = (import.meta.env.VITE_WS_BASE_URL ?? "").trim().replace(/\/+$/, "");
  const rawApi = (import.meta.env.VITE_API_BASE_URL ?? "").trim().replace(/\/+$/, "");

  if (rawWs) {
    const normalized = rawWs
      .replace(/^https:\/\//i, "wss://")
      .replace(/^http:\/\//i, "ws://")
      .replace(/\/api\/v1(\/ws)?$/i, "");
    return `${normalized}/api/v1/ws`;
  }

  if (rawApi) {
    const normalized = rawApi
      .replace(/^https:\/\//i, "wss://")
      .replace(/^http:\/\//i, "ws://")
      .replace(/\/api\/v1$/i, "");
    return `${normalized}/api/v1/ws`;
  }

  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/api/v1/ws`;
}

export function WebSocketProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [connected, setConnected] = useState(false);
  const [lastEvent, setLastEvent] = useState<WsEnvelope | null>(null);
  const listenersRef = useRef<Set<WsListener>>(new Set());

  const subscribe = useCallback((listener: WsListener) => {
    listenersRef.current.add(listener);
    return () => {
      listenersRef.current.delete(listener);
    };
  }, []);

  useEffect(() => {
    const token = getStoredToken();
    if (!user || !token) {
      setConnected(false);
      return;
    }

    let closedByUser = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | undefined;
    let attempt = 0;
    let hasConnectedOnce = false;

    const connect = () => {
      const wsUrl = resolveWsUrl();
      ws = new WebSocket(wsUrl);

      ws.onopen = () => {
        ws?.send(JSON.stringify({ type: "auth", token }));
      };

      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data) as WsEnvelope;
          if (msg.event === "auth.ok") {
            attempt = 0;
            setConnected(true);
            if (hasConnectedOnce) {
              listenersRef.current.forEach((fn) => fn({ event: "ws.reconnected" }));
            }
            hasConnectedOnce = true;
            return;
          }
          if (msg.event === "ping") {
            ws?.send("pong");
            return;
          }
          setLastEvent(msg);
          listenersRef.current.forEach((fn) => fn(msg));
        } catch {
          // Ignore malformed non-JSON frames
        }
      };

      ws.onclose = (evt) => {
        setConnected(false);
        if (evt.code === 1008) {
          closedByUser = true;
          setStoredToken(null);
          window.dispatchEvent(new Event("csp:unauthorized"));
          return;
        }
        if (!closedByUser) {
          const delay = Math.min(10000, 1000 * 2 ** attempt);
          attempt += 1;
          reconnectTimer = window.setTimeout(connect, delay);
        }
      };
    };

    connect();

    return () => {
      closedByUser = true;
      if (reconnectTimer !== undefined) {
        window.clearTimeout(reconnectTimer);
      }
      ws?.close();
    };
  }, [user]);

  return (
    <WsContext.Provider value={{ connected, lastEvent, subscribe }}>
      {children}
    </WsContext.Provider>
  );
}

export function useWebSocket(): WsContextValue {
  return useContext(WsContext);
}
