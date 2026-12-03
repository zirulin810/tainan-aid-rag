import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { TainanAidChat } from "../src/widget";

beforeAll(() => {
  if (!customElements.get("tainan-aid-chat")) customElements.define("tainan-aid-chat", TainanAidChat);
});

afterEach(() => {
  document.body.innerHTML = "";
  sessionStorage.clear();
  vi.unstubAllGlobals();
});

function sseResponse(events: [string, object][]): Response {
  const text = events.map(([e, d]) => `event: ${e}\ndata: ${JSON.stringify(d)}\n\n`).join("");
  const bytes = new TextEncoder().encode(text);
  const body = new ReadableStream({
    start(c) {
      // 分成好幾段送，模擬串流
      for (let i = 0; i < bytes.length; i += 7) c.enqueue(bytes.slice(i, i + 7));
      c.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

function mount(): TainanAidChat {
  const el = document.createElement("tainan-aid-chat") as TainanAidChat;
  el.setAttribute("api", "https://api.example.com/");
  document.body.append(el);
  return el;
}

function one(el: TainanAidChat, selector: string): HTMLElement {
  return el.shadowRoot!.querySelector(selector) as HTMLElement;
}

function all(el: TainanAidChat, selector: string): HTMLElement[] {
  return Array.from(el.shadowRoot!.querySelectorAll(selector)) as HTMLElement[];
}

function sentMessages(fetchMock: ReturnType<typeof vi.fn>, call = 0) {
  return JSON.parse(fetchMock.mock.calls[call][1].body).messages;
}

describe("懸浮球", () => {
  it("一開始只有球，點了才打開對話框", () => {
    const el = mount();
    expect(one(el, ".panel").hidden).toBe(true);
    one(el, ".ball").click();
    expect(one(el, ".panel").hidden).toBe(false);
    expect(one(el, ".ball").getAttribute("aria-expanded")).toBe("true");
  });

  it("點頁面其他地方會關閉，點對話框裡面不會", () => {
    const outside = document.createElement("p");
    document.body.append(outside);
    const el = mount();
    const press = (target: Element) =>
      target.dispatchEvent(new Event("pointerdown", { bubbles: true, composed: true }));
    one(el, ".ball").click();

    press(one(el, "textarea"));
    expect(one(el, ".panel").hidden).toBe(false);

    press(outside);
    expect(one(el, ".panel").hidden).toBe(true);
    expect(one(el, ".ball").getAttribute("aria-expanded")).toBe("false");
  });

  it("按叉叉會隱藏整個小幫手，同一個分頁換頁後也不再出現", () => {
    const el = mount();
    one(el, ".ball").click();
    one(el, ".dismiss").click();
    expect(el.style.display).toBe("none");
    expect(one(el, ".panel").hidden).toBe(true);
    document.body.innerHTML = "";
    expect(mount().style.display).toBe("none");
  });

  it("放大鈕切換大視窗", () => {
    const el = mount();
    one(el, ".ball").click();
    one(el, ".expand").click();
    expect(one(el, ".panel").classList.contains("expanded")).toBe(true);
    expect(one(el, ".expand").getAttribute("aria-label")).toBe("縮小對話框");
    one(el, ".expand").click();
    expect(one(el, ".panel").classList.contains("expanded")).toBe(false);
  });

  it("按住懸浮球拖曳可以移動，放開時不會開關對話框，位置會記住", () => {
    const el = mount();
    const ball = one(el, ".ball");
    const at = (type: string, x: number, y: number) =>
      ball.dispatchEvent(new PointerEvent(type, { bubbles: true, composed: true, button: 0, pointerId: 1, clientX: x, clientY: y }));
    at("pointerdown", 900, 700);
    at("pointermove", 700, 400);
    at("pointerup", 700, 400);
    ball.click();
    expect(one(el, ".panel").hidden).toBe(true);
    const dock = one(el, ".dock");
    expect(dock.style.right).not.toBe("");
    expect(JSON.parse(sessionStorage.getItem("tac-pos")!)).toEqual({
      right: parseFloat(dock.style.right), bottom: parseFloat(dock.style.bottom),
    });
  });

  it("小移動算點一下，照常打開對話框", () => {
    const el = mount();
    const ball = one(el, ".ball");
    const at = (type: string, x: number, y: number) =>
      ball.dispatchEvent(new PointerEvent(type, { bubbles: true, composed: true, button: 0, pointerId: 1, clientX: x, clientY: y }));
    at("pointerdown", 900, 700);
    at("pointermove", 902, 701);
    at("pointerup", 902, 701);
    ball.click();
    expect(one(el, ".panel").hidden).toBe(false);
  });

  it("網站可以用 CSS 變數覆蓋外觀數值", () => {
    const style = document.createElement("style");
    style.textContent = "tainan-aid-chat { --tac-panel-gap: 40px; }";
    document.head.append(style);
    const el = mount();
    expect(getComputedStyle(el).getPropertyValue("--tac-panel-gap").trim()).toBe("40px");
    expect((el as unknown as { cssPx(n: string, f: number): number }).cssPx("--tac-panel-gap", 20)).toBe(40);
    expect((el as unknown as { cssPx(n: string, f: number): number }).cssPx("--tac-nope", 20)).toBe(20);
    style.remove();
  });

  it("串流回答逐段顯示，結束後附出處", async () => {
    const fetchMock = vi.fn().mockResolvedValue(sseResponse([
      ["token", { text: "**最高 25,000 元**" }],
      ["token", { text: "（項次 14）" }],
      ["done", { citations: [{ title: "基準表 項次14 電動輪椅-基礎型", url: "https://sab.tainan.gov.tw/x" }] }],
    ]));
    vi.stubGlobal("fetch", fetchMock);
    const el = mount();
    await el.ask("電動輪椅補助多少");

    expect(fetchMock.mock.calls[0][0]).toBe("https://api.example.com/api/chat");
    expect(sentMessages(fetchMock)).toEqual([{ role: "user", content: "電動輪椅補助多少" }]);

    const bot = all(el, ".msg.bot").at(-1)!;
    expect(bot.querySelector("strong")!.textContent).toBe("最高 25,000 元");
    const link = bot.querySelector(".sources a") as HTMLAnchorElement;
    expect(link.textContent).toBe("基準表 項次14 電動輪椅-基礎型");
    expect(link.target).toBe("_blank");
  });

  it("第二題會帶上第一輪的問答當上下文", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(sseResponse([["token", { text: "25,000 元" }], ["done", { citations: [] }]]))
      .mockResolvedValueOnce(sseResponse([["token", { text: "30,000 元" }], ["done", { citations: [] }]]));
    vi.stubGlobal("fetch", fetchMock);
    const el = mount();
    await el.ask("基礎型多少");
    await el.ask("那進階型呢");
    expect(sentMessages(fetchMock, 1)).toEqual([
      { role: "user", content: "基礎型多少" },
      { role: "assistant", content: "25,000 元" },
      { role: "user", content: "那進階型呢" },
    ]);
  });

  it("問太快被限流時顯示好懂的訊息", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 429 })));
    const el = mount();
    await el.ask("問題");
    expect(one(el, ".msg.error").textContent).toContain("等一分鐘");
  });

  it("網路斷線時顯示好懂的訊息", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const el = mount();
    await el.ask("問題");
    expect(one(el, ".msg.error").textContent).toContain("連不上");
  });

  it("後端回 error 事件時顯示訊息，且這題不列入上下文", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(sseResponse([["error", { message: "服務暫時無法使用" }]]))
      .mockResolvedValueOnce(sseResponse([["done", { citations: [] }]]));
    vi.stubGlobal("fetch", fetchMock);
    const el = mount();
    await el.ask("第一題");
    expect(one(el, ".msg.error").textContent).toBe("服務暫時無法使用");
    await el.ask("第二題");
    expect(sentMessages(fetchMock, 1)).toHaveLength(1);
  });

  it("有出處清單時，不重複顯示模型自己寫的出處段落", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(sseResponse([
      ["token", { text: "要先申請。\n\n**出處**\n- 補助辦法 第 9 條\n\n本回答僅供參考。" }],
      ["done", { citations: [{ title: "身心障礙者輔具費用補助辦法 第9條", url: "https://law.moj.gov.tw/x" }] }],
    ])));
    const el = mount();
    await el.ask("要先申請嗎");
    const bot = all(el, ".msg.bot").at(-1)!;
    expect(bot.textContent).not.toContain("補助辦法 第 9 條");
    expect(bot.textContent).toContain("本回答僅供參考。");
    expect(bot.querySelectorAll(".sources a")).toHaveLength(1);
  });

  it("沒有出處清單時，保留模型寫的出處", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(sseResponse([
      ["token", { text: "要先申請。\n\n出處：補助辦法第 9 條" }],
      ["done", { citations: [] }],
    ])));
    const el = mount();
    await el.ask("要先申請嗎");
    expect(all(el, ".msg.bot").at(-1)!.textContent).toContain("出處：補助辦法第 9 條");
  });

  it("相關提問不顯示在回答裡，改成可以點的按鈕", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(sseResponse([
        ["token", { text: "最高 5 萬元。\n\n【相" }],
        ["token", { text: "關提問】\n- 要準備哪些文件？" }],
        ["done", { citations: [], suggestions: ["要準備哪些文件？", "多久可以再申請？"] }],
      ]))
      .mockResolvedValueOnce(sseResponse([["token", { text: "要帶身分證。" }], ["done", { citations: [] }]]));
    vi.stubGlobal("fetch", fetchMock);
    const el = mount();
    await el.ask("電動輪椅補助多少");
    const bot = all(el, ".msg.bot").at(-1)!;
    expect(bot.textContent).not.toContain("相關提問");
    const chips = Array.from(bot.querySelectorAll(".chip")).map((c) => c.textContent);
    expect(chips).toEqual(["要準備哪些文件？", "多久可以再申請？"]);

    (bot.querySelector(".chip") as HTMLButtonElement).click();
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    const sent = sentMessages(fetchMock, 1);
    expect(sent.at(-1)).toEqual({ role: "user", content: "要準備哪些文件？" });
    expect(sent[1]).toEqual({ role: "assistant", content: "最高 5 萬元。" });   // 上下文不含相關提問
  });

  it("送使用事件到 GA4，而且不送任何內容", async () => {
    const gtag = vi.fn();
    vi.stubGlobal("gtag", gtag);
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(sseResponse([
        ["token", { text: "最高 5 萬元。" }],
        ["done", { citations: [{ title: "基準表 項次14", url: "https://sab.tainan.gov.tw/x" }],
                   suggestions: ["要準備哪些文件？"] }],
      ]))
      .mockResolvedValueOnce(sseResponse([["error", { message: "服務暫時無法使用" }]])));
    const el = mount();
    one(el, ".ball").click();
    one(el, ".close").click();
    one(el, ".ball").click();                                  // 再打開一次也算
    (one(el, ".chip") as HTMLButtonElement).click();           // 歡迎訊息的範例問題
    await vi.waitFor(() => expect(one(el, ".sources a")).not.toBeNull());
    const link = one(el, ".sources a");
    link.addEventListener("click", (e) => e.preventDefault()); // 測試裡不真的開新分頁
    link.click();
    const bot = all(el, ".msg.bot").at(-1)!;
    (bot.querySelector(".chip") as HTMLButtonElement).click(); // 相關提問
    await vi.waitFor(() => expect(one(el, ".msg.error")).not.toBeNull());

    const names = gtag.mock.calls.map((c) => c[1]);
    expect(names).toEqual([
      "aid_chat_open", "aid_chat_open",
      "aid_chat_starter_click", "aid_chat_question", "aid_chat_source_click",
      "aid_chat_suggestion_click", "aid_chat_question", "aid_chat_error",
    ]);
    expect(gtag.mock.calls.every((c) => c[0] === "event" && Object.keys(c[2] ?? {}).length === 0)).toBe(true);
  });

  it("網站沒有 GA4 時照常運作", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(sseResponse([["done", { citations: [] }]])));
    const el = mount();
    one(el, ".ball").click();
    await el.ask("問題");
    expect(one(el, ".msg.error")).toBeNull();
  });

  it("出處只接受 http 網址", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(sseResponse([
      ["token", { text: "回答" }],
      ["done", { citations: [{ title: "壞連結", url: "javascript:alert(1)" }] }],
    ])));
    const el = mount();
    await el.ask("問題");
    expect(one(el, ".sources")).toBeNull();
  });

  it("使用者輸入的文字不會被當成 HTML", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(sseResponse([["done", { citations: [] }]])));
    const el = mount();
    await el.ask("<img src=x onerror=alert(1)>");
    expect(one(el, ".msg.user").innerHTML).not.toContain("<img");
  });

  it("超過 500 字會被截斷", async () => {
    const fetchMock = vi.fn().mockResolvedValue(sseResponse([["done", { citations: [] }]]));
    vi.stubGlobal("fetch", fetchMock);
    const el = mount();
    await el.ask("字".repeat(600));
    expect(sentMessages(fetchMock)[0].content).toHaveLength(500);
  });

  it("點建議問題就直接發問", async () => {
    const fetchMock = vi.fn().mockResolvedValue(sseResponse([["done", { citations: [] }]]));
    vi.stubGlobal("fetch", fetchMock);
    const el = mount();
    all(el, ".chip")[0].click();
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(sentMessages(fetchMock)[0].content).toBe("電動輪椅最多補助多少？");
  });
});
