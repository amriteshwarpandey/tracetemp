"use client";

import { useEffect, useRef, useState } from "react";

const base = () =>
  process.env.NEXT_PUBLIC_WS_URL ??
  `${location.protocol === "https:" ? "wss" : "ws"}://${location.hostname}:8000`;

/** Listen to a WebSocket and reconnect with growing pauses. Returns whether it is connected. */
export function useLive(path: string | null, onMessage: (message: Record<string, unknown>) => void) {
  const [connected, setConnected] = useState(false);
  const handler = useRef(onMessage);
  useEffect(() => {
    handler.current = onMessage;
  });

  useEffect(() => {
    if (path === null) return;
    let socket: WebSocket | undefined;
    let timer: ReturnType<typeof setTimeout>;
    let pause = 1000;
    let stopped = false;

    const open = () => {
      socket = new WebSocket(`${base()}/api/v1${path}`);
      socket.onopen = () => {
        pause = 1000;
        setConnected(true);
      };
      socket.onmessage = (event) => handler.current(JSON.parse(event.data));
      socket.onclose = () => {
        setConnected(false);
        if (stopped) return;
        timer = setTimeout(open, pause);
        pause = Math.min(pause * 2, 30_000);
      };
    };
    open();
    return () => {
      stopped = true;
      clearTimeout(timer);
      socket?.close();
    };
  }, [path]);

  return connected;
}
