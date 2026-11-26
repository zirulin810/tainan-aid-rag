/**
 * <tainan-aid-chat api="https://..."> 懸浮球對話框。
 *
 * - Web Component：自訂一個 HTML 標籤，網站只要放這個標籤（或載入 widget.js 自動放）就能用
 * - Shadow DOM：元件的 HTML 和 CSS 關在自己的小盒子裡，不會被東光網站的樣式影響，也不會影響網站
 * - 對話只存在這個元件的記憶體（this.messages），重新整理或關掉分頁就消失
 */

import { streamChat, type ChatMessage, type Citation } from "./api";
import { track } from "./analytics";
import { escapeHtml, renderMarkdown, stripSourcesSection, visibleAnswer } from "./markdown";

const MAX_CHARS = 500;
const MAX_HISTORY = 19; // 後端最多收 20 則（10 輪），加上這次的問題

const SUGGESTIONS = [
  "電動輪椅最多補助多少？",
  "買輔具前要先申請嗎？",
  "長照租輪椅要自付多少？",
];

// 輸入框裡的淡色範例，每問完一題換下一個。跟歡迎訊息的範例不重複
const PLACEHOLDERS = [
  "例如：助聽器補助怎麼申請？",
  "例如：輔具多久可以再申請一次？",
  "例如：申請補助要準備哪些文件？",
];

const ICON_CHAT = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-4.2 3.4c-.5.4-1.3 0-1.3-.6V16A2.5 2.5 0 0 1 4 13.5z" fill="currentColor"/></svg>`;
const ICON_CLOSE = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>`;
const ICON_SEND = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12l15-7-5 15-2.5-6.5z" fill="currentColor"/></svg>`;

const STYLE = /* css */ `
:host {
  /* 配色取自東光網站 assets/css/design-system.css（暖橘品牌色、米白底）。
     網站沒有深色模式，懸浮球也固定用淺色，才不會跟網站不搭 */
  --tac-accent: #E8681A;       /* --color-primary：懸浮球、標題列、送出鈕 */
  --tac-accent-ink: #ffffff;
  --tac-accent-text: #C25007;  /* --color-primary-dark：白底上的連結與按鈕文字，對比較足 */
  --tac-bg: #ffffff;           /* --color-surface */
  --tac-surface: #FCF8F2;      /* --color-bg */
  --tac-ink: #33200F;          /* --color-text-primary */
  --tac-muted: #8A6A50;        /* --color-text-secondary */
  --tac-line: #F0DCC6;         /* --color-border */
  --tac-user: #FEF0E4;         /* --color-primary-pale */
  --tac-font: "Noto Sans TC", "Microsoft JhengHei", "PingFang TC", system-ui, sans-serif;
  all: initial;
}
/* 字型與文字顏色設在內層：網站的樣式選不到 Shadow DOM 裡的元素，只會透過繼承影響外層標籤 */
.ball, .panel { font-family: var(--tac-font); color: var(--tac-ink); }
* { box-sizing: border-box; }
button { font: inherit; cursor: pointer; }
button:focus-visible, a:focus-visible {
  outline: 3px solid var(--tac-accent-text); outline-offset: 2px;
}

.ball {
  position: fixed; right: 20px; bottom: 20px; z-index: 2147483000;
  width: 60px; height: 60px; border-radius: 50%; border: 0;
  background: var(--tac-accent); color: var(--tac-accent-ink);
  box-shadow: 0 6px 20px rgba(0,0,0,.22);
  display: grid; place-items: center;
}
.ball svg { width: 28px; height: 28px; }
.ball:hover { filter: brightness(1.08); }

.panel {
  position: fixed; right: 20px; bottom: 92px; z-index: 2147483000;
  width: 380px; height: min(600px, calc(100vh - 112px));
  background: var(--tac-bg); border: 1px solid var(--tac-line); border-radius: 14px;
  box-shadow: 0 12px 40px rgba(0,0,0,.25);
  display: flex; flex-direction: column; overflow: hidden;
  font-size: 15px; line-height: 1.65;
}
.panel[hidden] { display: none; }

header {
  display: flex; align-items: center; gap: 10px; padding: 12px 12px 12px 16px;
  background: var(--tac-accent); color: var(--tac-accent-ink);
}
header h2 { flex: 1; min-width: 0; margin: 0; font-size: 16px; font-weight: 700; line-height: 1.3; }
.close { border: 0; background: transparent; color: inherit; width: 36px; height: 36px; border-radius: 8px; display: grid; place-items: center; }
.close svg { width: 20px; height: 20px; }
.close:hover { background: rgba(255,255,255,.15); }

.log { flex: 1; overflow-y: auto; padding: 14px; display: flex; flex-direction: column; gap: 12px; background: var(--tac-surface); }
.msg { max-width: 92%; padding: 10px 12px; border-radius: 12px; overflow-wrap: anywhere; }
.msg.user { align-self: flex-end; background: var(--tac-user); border-bottom-right-radius: 4px; white-space: pre-wrap; }
.msg.bot { align-self: flex-start; background: var(--tac-bg); border: 1px solid var(--tac-line); border-bottom-left-radius: 4px; }
.msg.bot p { margin: 0 0 6px; }
.msg.bot p:last-child { margin-bottom: 0; }
.msg.bot ul, .msg.bot ol { margin: 4px 0 8px; padding-left: 20px; }
.msg.bot a { color: var(--tac-accent-text); }
.msg.bot .table { overflow-x: auto; margin: 6px 0; }
.msg.bot table { border-collapse: collapse; font-size: 13.5px; }
.msg.bot th, .msg.bot td { border: 1px solid var(--tac-line); padding: 4px 8px; text-align: left; }
.msg.error { align-self: stretch; background: transparent; border: 1px dashed var(--tac-muted); color: var(--tac-muted); font-size: 14px; }

.sources { margin-top: 8px; padding-top: 8px; border-top: 1px dashed var(--tac-line); font-size: 13px; }
.sources b { display: block; color: var(--tac-muted); font-weight: 500; margin-bottom: 2px; }
.sources ul { margin: 0; padding-left: 18px; }

.typing { display: inline-flex; gap: 4px; padding: 4px 0; }
.typing i { width: 7px; height: 7px; border-radius: 50%; background: var(--tac-muted); animation: blink 1.2s infinite both; }
.typing i:nth-child(2) { animation-delay: .2s; } .typing i:nth-child(3) { animation-delay: .4s; }
@keyframes blink { 0%, 80%, 100% { opacity: .25; } 40% { opacity: 1; } }

.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.sources + .chips, .msg.bot > .chips { margin-top: 10px; }
/* 圓角用固定值而不是 999px：單行時看起來一樣是膠囊，問題太長換成兩行時才不會變成橢圓 */
.chip { border: 1px solid var(--tac-accent); color: var(--tac-accent-text); background: var(--tac-bg); border-radius: 16px; padding: 5px 12px; font-size: 13.5px; line-height: 1.45; text-align: left; }
.chip:hover { background: var(--tac-user); }

form { display: flex; gap: 8px; align-items: flex-end; padding: 10px 12px 6px; border-top: 1px solid var(--tac-line); background: var(--tac-bg); }
textarea {
  flex: 1; min-width: 0; resize: none; font: inherit; color: inherit; background: var(--tac-surface);
  border: 1px solid var(--tac-line); border-radius: 10px; padding: 8px 10px; max-height: 120px; line-height: 1.5;
  overflow-y: hidden; /* 高度會跟著內容長；只有超過 max-height 才出現捲軸，見 onInput */
}
/* 點進輸入框時只把框線換成品牌橘，不加外圈 */
textarea:focus { outline: none; border-color: var(--tac-accent); }
/* 範例提問用淡色，只是提示可以問什麼，不搶回答的視線 */
textarea::placeholder { color: var(--tac-muted); opacity: .6; }
.send { flex: none; width: 42px; height: 42px; border: 0; border-radius: 10px; background: var(--tac-accent); color: var(--tac-accent-ink); display: grid; place-items: center; }
.send svg { width: 20px; height: 20px; }
.send:disabled { opacity: .4; cursor: default; }
.foot { padding: 0 12px 10px; font-size: 11.5px; color: var(--tac-muted); background: var(--tac-bg); }

@media (max-width: 480px) {
  .panel { inset: 0; width: auto; height: 100%; border-radius: 0; border: 0; }
  .ball { right: 16px; bottom: 16px; }
}
@media (prefers-reduced-motion: reduce) { .typing i { animation: none; opacity: .6; } }
`;

export class TainanAidChat extends HTMLElement {
  private messages: ChatMessage[] = [];
  private asked = 0;
  private busy = false;
  private root: ShadowRoot;
  private els!: {
    ball: HTMLButtonElement; panel: HTMLElement; log: HTMLElement; form: HTMLFormElement;
    input: HTMLTextAreaElement; send: HTMLButtonElement;
  };

  constructor() {
    super();
    this.root = this.attachShadow({ mode: "open" });
  }

  get api(): string {
    return this.getAttribute("api") ?? "";
  }

  connectedCallback(): void {
    if (this.els) return;
    this.root.innerHTML = `
      <style>${STYLE}</style>
      <button class="ball" type="button" aria-label="開啟輔具補助問答" aria-expanded="false">${ICON_CHAT}</button>
      <section class="panel" role="dialog" aria-label="輔具補助問答" hidden>
        <header>
          <h2>臺南輔具補助小幫手</h2>
          <button class="close" type="button" aria-label="關閉">${ICON_CLOSE}</button>
        </header>
        <div class="log" aria-live="polite"></div>
        <form>
          <textarea id="tac-input" rows="1" maxlength="${MAX_CHARS}" aria-label="輸入問題" placeholder="${PLACEHOLDERS[0]}"></textarea>
          <button class="send" type="submit" aria-label="送出" disabled>${ICON_SEND}</button>
        </form>
        <div class="foot">回答僅供參考，以臺南市政府社會局核定為準。</div>
      </section>`;
    const $ = <T extends Element>(s: string) => this.root.querySelector(s) as T;
    this.els = {
      ball: $(".ball"), panel: $(".panel"), log: $(".log"), form: $("form"),
      input: $("textarea"), send: $(".send"),
    };
    this.els.ball.addEventListener("click", () => this.toggle());
    $(".close").addEventListener("click", () => this.toggle(false));
    this.els.panel.addEventListener("keydown", (e) => {
      if ((e as KeyboardEvent).key === "Escape") this.toggle(false);
    });
    this.els.input.addEventListener("input", () => this.onInput());
    this.els.input.addEventListener("keydown", (e) => {
      // Enter 送出，Shift+Enter 換行；中文輸入法選字時按的 Enter 不算
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        this.els.form.requestSubmit();
      }
    });
    this.els.form.addEventListener("submit", (e) => {
      e.preventDefault();
      void this.ask(this.els.input.value);
    });
    // 點頁面其他地方就關閉。事件從 Shadow DOM 冒出來時 target 會變成元件本身，
    // 所以用 composedPath 判斷點的是不是懸浮球或對話框
    document.addEventListener("pointerdown", (e) => {
      if (!this.els.panel.hidden && !e.composedPath().includes(this)) this.toggle(false, false);
    });
    // 出處連結是回答完才畫上去的，用事件委派統一記錄點擊
    this.els.log.addEventListener("click", (e) => {
      if ((e.target as Element).closest?.(".sources a")) track("aid_chat_source_click");
    });
    this.showWelcome();
  }

  /** refocus：關閉時把焦點移回懸浮球（鍵盤操作用）；點外面關閉時不搶走焦點 */
  toggle(open = this.els.panel.hidden, refocus = true): void {
    if (open && this.els.panel.hidden) track("aid_chat_open");
    this.els.panel.hidden = !open;
    this.els.ball.setAttribute("aria-expanded", String(open));
    this.els.ball.setAttribute("aria-label", open ? "關閉輔具補助問答" : "開啟輔具補助問答");
    if (open) this.els.input.focus();
    else if (refocus) this.els.ball.focus();
  }

  private onInput(): void {
    const { input, send } = this.els;
    // scrollHeight 不含上下框線；box-sizing 是 border-box，要把框線加回去，
    // 不然高度差 2px，瀏覽器會顯示捲軸的上下箭頭
    input.style.height = "auto";
    const border = input.offsetHeight - input.clientHeight;
    const max = parseFloat(getComputedStyle(input).maxHeight) || Infinity;
    const height = input.scrollHeight + border;
    input.style.height = `${Math.min(height, max)}px`;
    input.style.overflowY = height > max ? "auto" : "hidden";
    const n = input.value.trim().length;
    send.disabled = this.busy || n === 0;
  }

  private showWelcome(): void {
    const box = this.addBubble("bot");
    box.innerHTML = `<p>您好！我可以回答<strong>臺南市輔具補助</strong>的問題，包含身障輔具、醫療輔具和長照輔具的補助金額、申請資格、流程和文件。回答會附上法規出處。</p>
      <p>請不要輸入身分證字號、電話等個人資料。</p>
      ${this.chipsHtml(SUGGESTIONS)}`;
    box.querySelectorAll<HTMLButtonElement>(".chip").forEach((chip) =>
      chip.addEventListener("click", () => void this.ask(chip.textContent ?? "", "starter")),
    );
  }

  private addBubble(kind: "user" | "bot" | "error"): HTMLElement {
    const div = document.createElement("div");
    div.className = `msg ${kind}`;
    this.els.log.append(div);
    this.scrollToEnd();
    return div;
  }

  private scrollToEnd(): void {
    this.els.log.scrollTop = this.els.log.scrollHeight;
  }

  private setBusy(busy: boolean): void {
    this.busy = busy;
    this.els.input.disabled = busy;
    this.onInput();
  }

  /** via：問題從哪裡來，只用在統計（打字、歡迎訊息的範例、回答下方的相關提問） */
  async ask(raw: string, via: "typed" | "starter" | "suggestion" = "typed"): Promise<void> {
    const question = raw.trim().slice(0, MAX_CHARS);
    if (!question || this.busy) return;
    if (!this.api) {
      this.addBubble("error").textContent = "尚未設定問答服務網址（data-api）。";
      return;
    }
    if (via === "starter") track("aid_chat_starter_click");
    if (via === "suggestion") track("aid_chat_suggestion_click");
    track("aid_chat_question");
    this.els.input.value = "";
    this.els.input.placeholder = PLACEHOLDERS[++this.asked % PLACEHOLDERS.length];
    this.addBubble("user").textContent = question;
    const bot = this.addBubble("bot");
    bot.innerHTML = `<span class="typing" aria-label="正在回答"><i></i><i></i><i></i></span>`;
    this.setBusy(true);

    const history = this.messages.slice(-MAX_HISTORY);
    let answer = "";
    const result = await streamChat(this.api, [...history, { role: "user", content: question }], {
      onToken: (text) => {
        answer += text;
        bot.innerHTML = renderMarkdown(visibleAnswer(answer));
        this.scrollToEnd();
      },
    });

    if (result.error) {
      track("aid_chat_error");
      if (!answer) bot.remove();
      this.addBubble("error").textContent = result.error;
    } else {
      const body = visibleAnswer(answer);
      const sources = this.sourcesHtml(result.citations);
      // 有整理好的出處清單時，拿掉模型自己寫的出處段落，避免重複
      const shown = sources ? stripSourcesSection(body) : body;
      bot.innerHTML = renderMarkdown(shown) + sources + this.chipsHtml(result.suggestions ?? []);
      bot.querySelectorAll<HTMLButtonElement>(".chip").forEach((chip) =>
        chip.addEventListener("click", () => void this.ask(chip.textContent ?? "", "suggestion")),
      );
      // 只把成功的問答留在記憶體，下一題當上下文；被擋下的上限訊息不算
      if (!result.limited) {
        this.messages.push({ role: "user", content: question }, { role: "assistant", content: body });
      }
    }
    this.setBusy(false);
    this.scrollToEnd();
    this.els.input.focus();
  }

  private chipsHtml(questions: string[]): string {
    if (!questions.length) return "";
    const chips = questions.map((q) => `<button type="button" class="chip">${escapeHtml(q)}</button>`).join("");
    return `<div class="chips">${chips}</div>`;
  }

  private sourcesHtml(citations: Citation[]): string {
    const safe = citations.filter((c) => /^https?:\/\//.test(c.url));
    if (!safe.length) return "";
    const items = safe
      .map((c) => `<li><a href="${escapeHtml(c.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(c.title)}</a></li>`)
      .join("");
    return `<div class="sources"><b>出處</b><ul>${items}</ul></div>`;
  }
}
