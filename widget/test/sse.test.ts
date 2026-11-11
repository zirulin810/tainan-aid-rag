import { describe, expect, it } from "vitest";
import { parseBlock, readSse } from "../src/sse";

function streamOf(chunks: Uint8Array[]): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(c) {
      chunks.forEach((x) => c.enqueue(x));
      c.close();
    },
  });
}

async function collect(chunks: Uint8Array[]) {
  const out = [];
  for await (const ev of readSse(streamOf(chunks))) out.push(ev);
  return out;
}

describe("SSE 解析", () => {
  it("解析單一事件", () => {
    expect(parseBlock('event: token\ndata: {"text":"可以"}')).toEqual({ event: "token", data: '{"text":"可以"}' });
  });

  it("沒有 data 的區塊略過", () => {
    expect(parseBlock(": keep-alive")).toBeNull();
  });

  it("事件被切成好幾段送來也能接起來", async () => {
    const text = 'event: token\ndata: {"text":"申請"}\n\nevent: done\ndata: {"citations":[]}\n\n';
    const bytes = new TextEncoder().encode(text);
    // 一個位元組一個位元組送，連中文字都被切斷
    const evs = await collect(Array.from(bytes, (b) => new Uint8Array([b])));
    expect(evs.map((e) => e.event)).toEqual(["token", "done"]);
    expect(JSON.parse(evs[0].data).text).toBe("申請");
  });

  it("最後一個事件沒有空行結尾也會送出", async () => {
    const evs = await collect([new TextEncoder().encode('event: done\ndata: {"citations":[]}')]);
    expect(evs).toHaveLength(1);
  });
});
