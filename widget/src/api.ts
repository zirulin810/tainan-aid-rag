/** 呼叫後端 POST /api/chat，把串流回來的事件轉成回呼。 */

import { readSse } from "./sse";

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface Citation {
  title: string;
  url: string;
}

export interface Handlers {
  onToken: (text: string) => void;
}

export interface ChatResult {
  citations: Citation[];
  suggestions?: string[];
  limited?: boolean;
  error?: string;
}

/** 後端或網路出錯時給民眾看的訊息；技術細節不顯示。 */
export function errorMessage(status: number): string {
  if (status === 429) return "您問得有點快，請等一分鐘後再試。";
  if (status === 422) return "問題太長或格式不對，請精簡到 500 字以內再試。";
  return "抱歉，問答服務暫時無法使用，請稍後再試。";
}

export async function streamChat(
  apiBase: string,
  messages: ChatMessage[],
  handlers: Handlers,
  signal?: AbortSignal,
): Promise<ChatResult> {
  let resp: Response;
  try {
    resp = await fetch(`${apiBase.replace(/\/$/, "")}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ messages }),
      signal,
    });
  } catch {
    return { citations: [], error: "連不上問答服務，請檢查網路後再試。" };
  }
  if (!resp.ok || !resp.body) return { citations: [], error: errorMessage(resp.status) };

  for await (const ev of readSse(resp.body)) {
    const data = JSON.parse(ev.data);
    if (ev.event === "token") handlers.onToken(data.text);
    else if (ev.event === "done") {
      return { citations: data.citations ?? [], suggestions: data.suggestions ?? [], limited: data.limited };
    }
    else if (ev.event === "error") return { citations: [], error: data.message };
  }
  // 串流中途斷掉、沒收到 done
  return { citations: [], error: "連線中斷，回答可能不完整，請再問一次。" };
}
