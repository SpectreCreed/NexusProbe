import { getAuthToken } from "@/lib/api";

export interface SSEEvent {
  id?: number;
  event: string;
  data: any;
}

const TERMINAL_STAGES = new Set(["completed", "failed", "deep_scan_completed"]);

function parseSSEFrame(rawFrame: string): SSEEvent | null {
  const lines = rawFrame.split(/\r?\n/);
  let id: number | undefined;
  let event = "message";
  const dataLines: string[] = [];

  for (const line of lines) {
    if (!line || line.startsWith(":")) {
      continue;
    }
    if (line.startsWith("id:")) {
      const parsed = Number(line.slice(3).trim());
      if (!Number.isNaN(parsed)) id = parsed;
    } else if (line.startsWith("event:")) {
      event = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trimStart());
    }
  }

  if (dataLines.length === 0) {
    return null;
  }

  const rawData = dataLines.join("\n");
  let data: any = rawData;
  try {
    data = JSON.parse(rawData);
  } catch {
    // keep raw string
  }

  return { id, event, data };
}

export async function streamSearchEvents(
  searchId: string,
  opts: {
    sinceSeq?: number;
    signal: AbortSignal;
    onEvent: (ev: SSEEvent) => void;
    onFallbackToPolling: () => void;
  }
): Promise<void> {
  let lastSeq = opts.sinceSeq ?? 0;
  let sawTerminal = false;
  let attempts = 0;

  while (attempts < 2 && !opts.signal.aborted && !sawTerminal) {
    attempts += 1;
    try {
      const headers: Record<string, string> = {
        Accept: "text/event-stream",
      };
      const token = getAuthToken();
      if (token) {
        headers["Authorization"] = `Bearer ${token}`;
      }

      const res = await fetch(
        `/api/v1/search/${searchId}/stream?since=${lastSeq}`,
        {
          method: "GET",
          headers,
          signal: opts.signal,
          cache: "no-store",
        }
      );

      if (!res.ok || !res.body) {
        throw new Error(`SSE HTTP ${res.status}`);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      while (!opts.signal.aborted) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split(/\r?\n\r?\n/);
        buffer = frames.pop() ?? "";

        for (const frame of frames) {
          const ev = parseSSEFrame(frame);
          if (!ev) continue;
          if (ev.id != null) {
            lastSeq = Math.max(lastSeq, ev.id);
          }
          opts.onEvent(ev);
          if (ev.event === "stage" && TERMINAL_STAGES.has(ev.data?.stage)) {
            sawTerminal = true;
          }
        }
      }

      if (buffer.trim()) {
        const trailing = parseSSEFrame(buffer);
        if (trailing) {
          if (trailing.id != null) lastSeq = Math.max(lastSeq, trailing.id);
          opts.onEvent(trailing);
          if (trailing.event === "stage" && TERMINAL_STAGES.has(trailing.data?.stage)) {
            sawTerminal = true;
          }
        }
      }

      if (sawTerminal || opts.signal.aborted) {
        return;
      }
      // Prepare for 1x reconnect from next seq
      lastSeq = lastSeq > 0 ? lastSeq + 1 : 0;
    } catch (err: any) {
      if (err?.name === "AbortError" || opts.signal.aborted) {
        return;
      }
      if (attempts >= 2) {
        opts.onFallbackToPolling();
        return;
      }
    }
  }

  if (!sawTerminal && !opts.signal.aborted) {
    opts.onFallbackToPolling();
  }
}
