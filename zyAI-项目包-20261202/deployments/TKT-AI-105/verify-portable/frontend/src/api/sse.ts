import { api, getAccessToken, setAccessToken } from "@/api/client";

export interface SseEvent {
  type: "meta" | "chunk" | "script" | "done" | "error";
  [key: string]: unknown;
}

export async function postSse(
  path: string,
  body: unknown,
  signal: AbortSignal,
  onEvent: (event: SseEvent) => void,
  retried = false,
): Promise<void> {
  const baseUrl = import.meta.env.VITE_API_BASE_URL || "/api/v1";
  const response = await fetch(`${baseUrl}${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(getAccessToken() ? { Authorization: `Bearer ${getAccessToken()}` } : {}),
    },
    credentials: "include",
    body: JSON.stringify(body),
    signal,
  });

  if (response.status === 401 && !retried) {
    const refreshed = await api.post("/auth/refresh");
    setAccessToken(refreshed.data.access_token);
    return postSse(path, body, signal, onEvent, true);
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(payload?.detail || `请求失败（${response.status}）`);
  }
  if (!response.body) {
    throw new Error("浏览器不支持流式响应");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });

    let boundary = buffer.indexOf("\n\n");
    while (boundary >= 0) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const dataLine = block
        .split("\n")
        .find((line) => line.startsWith("data: "));
      if (dataLine) {
        onEvent(JSON.parse(dataLine.slice(6)) as SseEvent);
      }
      boundary = buffer.indexOf("\n\n");
    }

    if (done) break;
  }
}
