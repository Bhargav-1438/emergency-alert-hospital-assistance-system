import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { getStoredToken } from "../api/client";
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
      const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
      const wsUrl = `${protocol}//${window.location.host}/api/v1/ws?token=${encodeURIComponent(token)}`;
      ws = new WebSocket(wsUrl);

      ws.onopen = () => {
        attempt = 0;
        setConnected(true);
        if (hasConnectedOnce) {
          listenersRef.current.forEach((fn) => fn({ event: "ws.reconnected" }));
        }
        hasConnectedOnce = true;
      };

      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data) as WsEnvelope;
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

      ws.onclose = () => {
        setConnected(false);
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
