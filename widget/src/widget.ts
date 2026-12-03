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

const DRAG_START = 6;    // 按住移動超過幾 px 才算拖曳，不然算點一下
const MOBILE = 480;      // 這個寬度以下對話框改成全螢幕

// 只存在這個分頁（sessionStorage）：換頁時懸浮球留在同一個位置、按過隱藏就不再出現；
// 關掉分頁下次再來就恢復預設，避免使用者隱藏後再也找不回來
const KEY_POS = "tac-pos";
const KEY_HIDDEN = "tac-hidden";

function load(key: string): string | null {
  try { return sessionStorage.getItem(key); } catch { return null; }
}

function save(key: string, value: string): void {
  try { sessionStorage.setItem(key, value); } catch { /* 無痕模式等情況存不了，照常運作 */ }
}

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
const ICON_EXPAND = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M10 20H4v-6M20 4l-6.5 6.5M4 20l6.5-6.5" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
const ICON_SHRINK = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 4l-6 6M14 5v5h5M4 20l6-6M10 19v-5H5" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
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

  /* 外觀尺寸。以下全部是預設值：嵌入的網站可以在自己的 CSS 對 tainan-aid-chat 標籤
     設定同名變數覆蓋（外層網站的設定優先於這裡），不用改這支程式。
     標 (px) 的會被程式拿去計算位置，只能用 px */
  --tac-font-size: 15px;            /* 對話框內文字大小 */
  --tac-ball-size: 60px;            /* 懸浮球直徑 */
  --tac-ball-right: 20px;           /* 懸浮球預設離視窗右邊 */
  --tac-ball-bottom: 20px;          /* 懸浮球預設離視窗下邊 */
  --tac-ball-shadow: 0 6px 20px rgba(0,0,0,.22);
  --tac-panel-width: 380px;         /* (px) 對話框寬度 */
  --tac-panel-height: 600px;        /* (px) 對話框最高高度，視窗不夠高時自動縮 */
  --tac-panel-gap: 20px;            /* (px) 對話框和懸浮球之間的距離 */
  --tac-edge: 12px;                 /* (px) 懸浮球、對話框離視窗邊緣至少留多少 */
  --tac-panel-radius: 14px;         /* 對話框圓角 */
  --tac-panel-shadow: 0 12px 40px rgba(0,0,0,.25);
  --tac-expanded-width: 880px;      /* 放大後最寬多少 */
  --tac-expanded-margin: 24px;      /* 放大後離視窗邊緣多少 */
  --tac-z: 2147483000;              /* 疊放順序，網站有東西蓋住球時調大 */
  all: initial;
}
/* 字型與文字顏色設在內層：網站的樣式選不到 Shadow DOM 裡的元素，只會透過繼承影響外層標籤 */
.dock, .panel { font-family: var(--tac-font); color: var(--tac-ink); }
* { box-sizing: border-box; }
button { font: inherit; cursor: pointer; }
button:focus-visible, a:focus-visible {
  outline: 3px solid var(--tac-accent-text); outline-offset: 2px;
}

/* dock 是懸浮球加上旁邊的隱藏鈕，拖曳時整組一起移動 */
.dock {
  position: fixed; right: var(--tac-ball-right); bottom: var(--tac-ball-bottom); z-index: var(--tac-z);
  width: var(--tac-ball-size); height: var(--tac-ball-size);
}
.dock[hidden] { display: none; }
.ball {
  width: 100%; height: 100%; border-radius: 50%; border: 0;
  background: var(--tac-accent); color: var(--tac-accent-ink);
  box-shadow: var(--tac-ball-shadow);
  display: grid; place-items: center;
  touch-action: none; /* 手機上按住拖曳時不要捲動頁面 */
  cursor: grab;
}
.dock.dragging .ball { cursor: grabbing; filter: brightness(1.08); }
.ball svg { width: 47%; height: 47%; pointer-events: none; }
.ball:hover { filter: brightness(1.08); }
/* 左上角的小叉叉：不需要小幫手的人可以把它隱藏 */
.dismiss {
  position: absolute; top: -6px; left: -6px; width: 24px; height: 24px; padding: 0;
  border-radius: 50%; border: 1px solid var(--tac-line); background: var(--tac-bg); color: var(--tac-muted);
  box-shadow: 0 2px 6px rgba(0,0,0,.18); display: grid; place-items: center;
}
.dismiss svg { width: 14px; height: 14px; }
.dismiss:hover { color: var(--tac-ink); }
/* 有滑鼠的裝置平常先藏起來，移到懸浮球上才出現；手機沒有 hover，一直顯示 */
@media (hover: hover) {
  .dismiss { opacity: 0; transition: opacity .15s; }
  .dock:hover .dismiss, .dismiss:focus-visible { opacity: 1; }
}
.dock.dragging .dismiss { opacity: 0; }

/* 預設位置對應懸浮球在右下角；實際位置由 place() 依懸浮球位置計算 */
.panel {
  --tac-panel-bottom: calc(var(--tac-ball-bottom) + var(--tac-ball-size) + var(--tac-panel-gap));
  position: fixed; right: var(--tac-ball-right); bottom: var(--tac-panel-bottom); z-index: var(--tac-z);
  width: min(var(--tac-panel-width), calc(100vw - 2 * var(--tac-edge)));
  height: min(var(--tac-panel-height), calc(100vh - var(--tac-panel-bottom) - var(--tac-edge)));
  background: var(--tac-bg); border: 1px solid var(--tac-line); border-radius: var(--tac-panel-radius);
  box-shadow: var(--tac-panel-shadow);
  display: flex; flex-direction: column; overflow: hidden;
  font-size: var(--tac-font-size); line-height: 1.65;
}
.panel[hidden] { display: none; }
/* 放大：置中的大視窗 */
.panel.expanded {
  top: var(--tac-expanded-margin); left: 50%; right: auto; bottom: auto; transform: translateX(-50%);
  width: min(var(--tac-expanded-width), calc(100vw - 2 * var(--tac-expanded-margin)));
  height: calc(100vh - 2 * var(--tac-expanded-margin));
}

header {
  display: flex; align-items: center; gap: 10px; padding: 12px 12px 12px 16px;
  background: var(--tac-accent); color: var(--tac-accent-ink);
}
header h2 { flex: 1; min-width: 0; margin: 0; font-size: 16px; font-weight: 700; line-height: 1.3; }
.close, .expand { border: 0; background: transparent; color: inherit; width: 36px; height: 36px; border-radius: 8px; display: grid; place-items: center; }
.close svg { width: 20px; height: 20px; }
.expand svg { width: 18px; height: 18px; }
.close:hover, .expand:hover { background: rgba(255,255,255,.15); }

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
  .panel, .panel.expanded { inset: 0; width: auto; height: 100%; border-radius: 0; border: 0; transform: none; }
  .expand { display: none; }
}
@media (prefers-reduced-motion: reduce) { .typing i { animation: none; opacity: .6; } }
`;

export class TainanAidChat extends HTMLElement {
  private messages: ChatMessage[] = [];
  private asked = 0;
  private busy = false;
  private expanded = false;
  /** 懸浮球離視窗右邊、下邊的距離；null 代表沒拖過，用 CSS 的預設位置 */
  private pos: { right: number; bottom: number } | null = null;
  private drag: { id: number; x: number; y: number; right: number; bottom: number; moved: boolean } | null = null;
  private justDragged = false;
  private root: ShadowRoot;
  private els!: {
    dock: HTMLElement; ball: HTMLButtonElement; panel: HTMLElement; log: HTMLElement; form: HTMLFormElement;
    input: HTMLTextAreaElement; send: HTMLButtonElement; expand: HTMLButtonElement;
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
      <div class="dock">
        <button class="ball" type="button" aria-label="開啟輔具補助問答" aria-expanded="false" title="點一下開啟，按住可以拖曳移動">${ICON_CHAT}</button>
        <button class="dismiss" type="button" aria-label="隱藏輔具補助小幫手" title="隱藏小幫手">${ICON_CLOSE}</button>
      </div>
      <section class="panel" role="dialog" aria-label="輔具補助問答" hidden>
        <header>
          <h2>臺南輔具補助小幫手</h2>
          <button class="expand" type="button" aria-label="放大對話框" title="放大">${ICON_EXPAND}</button>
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
      dock: $(".dock"), ball: $(".ball"), panel: $(".panel"), log: $(".log"), form: $("form"),
      input: $("textarea"), send: $(".send"), expand: $(".expand"),
    };
    if (load(KEY_HIDDEN) === "1") this.style.display = "none";
    this.restorePosition();
    this.els.ball.addEventListener("click", () => {
      if (this.justDragged) return; // 拖曳放開時瀏覽器也會送 click，不要當成開關
      this.toggle();
    });
    this.els.ball.addEventListener("pointerdown", (e) => this.onDragStart(e));
    // 移動與放開聽整個視窗：拖得快時指標會先離開球，球自己收不到
    window.addEventListener("pointermove", (e) => this.onDragMove(e));
    window.addEventListener("pointerup", (e) => this.onDragEnd(e));
    window.addEventListener("pointercancel", (e) => this.onDragEnd(e));
    $(".dismiss").addEventListener("click", () => this.dismiss());
    this.els.expand.addEventListener("click", () => this.setExpanded(!this.expanded));
    $(".close").addEventListener("click", () => this.toggle(false));
    window.addEventListener("resize", () => {
      if (this.pos) this.moveDock(this.pos.right, this.pos.bottom);
      this.place();
    });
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
    if (open) this.place();
    this.els.panel.hidden = !open;
    this.els.ball.setAttribute("aria-expanded", String(open));
    this.els.ball.setAttribute("aria-label", open ? "關閉輔具補助問答" : "開啟輔具補助問答");
    if (open) this.els.input.focus();
    else if (refocus) this.els.ball.focus();
  }

  /** 隱藏整個小幫手（這個分頁之後換頁也不再出現） */
  dismiss(): void {
    track("aid_chat_dismiss");
    this.toggle(false, false);
    this.style.display = "none";
    save(KEY_HIDDEN, "1");
  }

  setExpanded(expanded: boolean): void {
    this.expanded = expanded;
    this.els.panel.classList.toggle("expanded", expanded);
    this.els.expand.innerHTML = expanded ? ICON_SHRINK : ICON_EXPAND;
    this.els.expand.setAttribute("aria-label", expanded ? "縮小對話框" : "放大對話框");
    this.els.expand.title = expanded ? "縮小" : "放大";
    this.place();
    this.scrollToEnd();
  }

  /**
   * 依懸浮球目前的位置決定對話框開在哪：
   * 球在畫面右半邊就和球的右緣對齊、往左展開，左半邊則往右展開；
   * 球上方空間夠就開在上方，不夠就開在下方，高度不超出視窗。
   * 放大模式和手機全螢幕交給 CSS，這裡清掉行內樣式即可。
   */
  private place(): void {
    const { panel, dock } = this.els;
    const s = panel.style;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    // 放大、手機全螢幕、或球沒拖過（在右下角預設位置）時，交給 CSS 決定
    if (this.expanded || vw <= MOBILE || !this.pos) {
      s.left = s.top = s.right = s.bottom = s.width = s.height = "";
      return;
    }
    const PANEL_W = this.cssPx("--tac-panel-width", 380);
    const PANEL_H = this.cssPx("--tac-panel-height", 600);
    const GAP = this.cssPx("--tac-panel-gap", 20);
    const EDGE = this.cssPx("--tac-edge", 12);
    const r = dock.getBoundingClientRect();
    const width = Math.min(PANEL_W, vw - EDGE * 2);
    let left = r.left + r.width / 2 >= vw / 2 ? r.right - width : r.left;
    left = Math.max(EDGE, Math.min(left, vw - EDGE - width));

    const above = r.top - GAP - EDGE;
    const below = vh - r.bottom - GAP - EDGE;
    const up = above >= Math.min(PANEL_H, 360) || above >= below;
    const height = Math.max(200, Math.min(PANEL_H, up ? above : below));
    let top = up ? r.top - GAP - height : r.bottom + GAP;
    top = Math.max(EDGE, Math.min(top, vh - EDGE - height));

    s.right = s.bottom = "auto";
    s.left = `${left}px`;
    s.top = `${top}px`;
    s.width = `${width}px`;
    s.height = `${height}px`;
  }

  /** 讀外觀變數（網站可覆蓋）的 px 數值，沒設或寫錯時用預設值 */
  private cssPx(name: string, fallback: number): number {
    const value = parseFloat(getComputedStyle(this).getPropertyValue(name));
    return Number.isFinite(value) ? value : fallback;
  }

  private restorePosition(): void {
    const saved = load(KEY_POS);
    if (!saved) return;
    try {
      const { right, bottom } = JSON.parse(saved);
      if (typeof right === "number" && typeof bottom === "number") this.moveDock(right, bottom);
    } catch { /* 存的值壞掉就用預設位置 */ }
  }

  /** 移動懸浮球，並限制在視窗範圍內 */
  private moveDock(right: number, bottom: number): void {
    const size = this.els.dock.offsetWidth || 60;
    const EDGE = this.cssPx("--tac-edge", 12);
    const clamp = (v: number, max: number) => Math.max(EDGE, Math.min(v, max - size - EDGE));
    this.pos = { right: clamp(right, window.innerWidth), bottom: clamp(bottom, window.innerHeight) };
    this.els.dock.style.right = `${this.pos.right}px`;
    this.els.dock.style.bottom = `${this.pos.bottom}px`;
  }

  private onDragStart(e: PointerEvent): void {
    if (e.button !== 0) return;
    const r = this.els.dock.getBoundingClientRect();
    this.drag = {
      id: e.pointerId, x: e.clientX, y: e.clientY,
      right: window.innerWidth - r.right, bottom: window.innerHeight - r.bottom, moved: false,
    };
  }

  private onDragMove(e: PointerEvent): void {
    const d = this.drag;
    if (!d || d.id !== e.pointerId) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.moved) {
      if (Math.hypot(dx, dy) < DRAG_START) return;
      d.moved = true;
      this.els.dock.classList.add("dragging");
    }
    this.moveDock(d.right - dx, d.bottom - dy);
    if (!this.els.panel.hidden) this.place();
  }

  private onDragEnd(e: PointerEvent): void {
    const d = this.drag;
    if (!d || d.id !== e.pointerId) return;
    this.drag = null;
    if (!d.moved) return;
    this.els.dock.classList.remove("dragging");
    if (this.pos) save(KEY_POS, JSON.stringify(this.pos));
    this.justDragged = true;
    setTimeout(() => { this.justDragged = false; }, 0);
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
