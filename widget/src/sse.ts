/**
 * 解析 Server-Sent Events。
 *
 * 瀏覽器內建的 EventSource 只能發 GET，我們的問答要用 POST 帶對話內容，
 * 所以改用 fetch 讀取串流，自己把「event: ...\ndata: ...\n\n」切成一個個事件。
 */

export interface SseEvent {
  event: string;
  data: string;
}

/** 把一段完整的事件文字轉成物件；沒有 data 的區塊（例如註解）回傳 null。 */
export function parseBlock(block: string): SseEvent | null {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
  }
  return data.length ? { event, data: data.join("\n") } : null;
}

/**
 * 從位元組串流一邊收、一邊吐出事件。
 * 網路送來的片段可能把一個事件、甚至一個中文字切成兩半，
 * 所以用 TextDecoder 的 stream 模式解碼，並把沒收完的部分留在 buffer 等下一段。
 */
export async function* readSse(body: ReadableStream<Uint8Array>): AsyncGenerator<SseEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = done ? "" : (blocks.pop() ?? "");
    for (const block of blocks) {
      const ev = parseBlock(block);
      if (ev) yield ev;
    }
    if (done) return;
  }
}
