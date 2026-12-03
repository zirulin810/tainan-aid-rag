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
const MOBILE_QUERY = "(max-width: 640px)"; // 手機：一律用小圓球，不顯示文字按鈕
const CHECK_DELAY = 120; // 捲動時多久檢查一次文字按鈕有沒有擋到東西（ms）
const SAMPLE_STEP = 8;   // 檢查時在按鈕範圍內每隔幾 px 取一個點

// 頁面上算「東西」的元素：壓到它們就縮成圓球。另外文字也算（見 contentAt）
const CONTENT_SELECTOR = "a,button,input,select,textarea,label,img,svg,video,canvas,iframe,picture,[role=button]";

// 只存在這個分頁（sessionStorage）：換頁時懸浮球留在同一個位置、按過隱藏就不再出現；
// 關掉分頁下次再來就恢復預設，避免使用者隱藏後再也找不回來
const KEY_POS = "tac-pos";
const KEY_HIDDEN = "tac-hidden";

type DockPos = { side: "left" | "right"; x: number; bottom: number };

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

  /* 外觀參數。以下全部是預設值：嵌入的網站可以在自己的 CSS 對 tainan-aid-chat 標籤
     設定同名變數覆蓋（外層網站的設定優先於這裡），不用改這支程式。
     標 (px) 的會被程式拿去計算位置，只能用 px */
  --tac-label: "補助問題問小幫手";    /* 電腦版文字按鈕上的字（要加引號） */
  --tac-font-size: 15px;            /* 對話框內文字大小 */
  --tac-pill-height: 50px;          /* 電腦版文字按鈕高度 */
  --tac-ball-size: 56px;            /* 電腦版縮成圓球時的直徑 */
  --tac-ball-size-mobile: 46px;     /* 手機版圓球直徑 */
  --tac-ball-right: 20px;           /* 按鈕預設離視窗右邊 */
  --tac-ball-bottom: 20px;          /* 按鈕預設離視窗下邊 */
  --tac-ball-shadow: 0 6px 20px rgba(0,0,0,.22);
  --tac-edge: 12px;                 /* (px) 拖曳時按鈕離視窗邊緣至少留多少 */
  --tac-drawer-width: 420px;        /* 側邊面板寬度（手機上自動佔滿） */
  --tac-drawer-expanded-width: 760px; /* 按放大鈕後的面板寬度 */
  --tac-panel-shadow: 0 0 40px rgba(0,0,0,.22);
  --tac-scrim: rgba(51,32,15,.28);  /* 面板打開時後面網頁蓋上的半透明顏色 */
  --tac-z: 2147483000;              /* 疊放順序，網站有東西蓋住按鈕時調大 */
  all: initial;
}
/* 字型與文字顏色設在內層：網站的樣式選不到 Shadow DOM 裡的元素，只會透過繼承影響外層標籤 */
.dock, .panel { font-family: var(--tac-font); color: var(--tac-ink); }
* { box-sizing: border-box; }
button { font: inherit; cursor: pointer; }
button:focus-visible, a:focus-visible {
  outline: 3px solid var(--tac-accent-text); outline-offset: 2px;
}

/* dock 是開啟按鈕加上旁邊的隱藏鈕，拖曳時整組一起移動。
   平常是圓球；加上 .wide 變成有字的膠囊按鈕（電腦版、而且沒擋到頁面上的東西時） */
.dock {
  --size: var(--tac-ball-size);
  position: fixed; right: var(--tac-ball-right); bottom: var(--tac-ball-bottom); z-index: var(--tac-z);
}
.dock.open { visibility: hidden; }  /* 面板打開時面板就是焦點，按鈕先藏起來 */
.ball {
  width: var(--size); height: var(--size); padding: 0; border-radius: 50%; border: 0;
  background: var(--tac-accent); color: var(--tac-accent-ink);
  box-shadow: var(--tac-ball-shadow);
  display: flex; align-items: center; justify-content: center; gap: 8px;
  touch-action: none; /* 手機上按住拖曳時不要捲動頁面 */
  white-space: nowrap;
}
.ball svg { width: calc(var(--size) * .46); height: calc(var(--size) * .46); flex: none; pointer-events: none; }
.ball .label { display: none; font-size: 15px; font-weight: 700; line-height: 1; pointer-events: none; }
.ball .label::after { content: var(--tac-label); }
.dock.wide .ball { width: auto; height: var(--tac-pill-height); padding: 0 20px 0 16px; border-radius: 999px; }
.dock.wide .ball svg { width: 22px; height: 22px; }
.dock.wide .label { display: block; }
.ball:hover { filter: brightness(1.08); }
.dock.dragging .ball { cursor: grabbing; filter: brightness(1.08); }
/* 角落的小叉叉：不需要小幫手的人可以把它隱藏 */
.dismiss {
  position: absolute; top: -7px; left: -7px; width: 22px; height: 22px; padding: 0;
  border-radius: 50%; border: 1px solid var(--tac-line); background: var(--tac-bg); color: var(--tac-muted);
  box-shadow: 0 2px 6px rgba(0,0,0,.18); display: grid; place-items: center;
}
.dock.at-left .dismiss { left: auto; right: -7px; }
.dismiss svg { width: 13px; height: 13px; }
.dismiss:hover { color: var(--tac-ink); }
/* 有滑鼠的裝置平常先藏起來，移到按鈕上才出現；手機沒有 hover，一直顯示 */
@media (hover: hover) {
  .dismiss { opacity: 0; transition: opacity .15s; }
  .dock:hover .dismiss, .dismiss:focus-visible { opacity: 1; }
}
.dock.dragging .dismiss { opacity: 0; }

/* 側邊面板：從按鈕所在的那一側滑出，和視窗一樣高 */
.scrim { position: fixed; inset: 0; z-index: var(--tac-z); background: var(--tac-scrim); }
.scrim[hidden] { display: none; }
.panel {
  position: fixed; top: 0; bottom: 0; right: 0; z-index: var(--tac-z);
  width: min(var(--tac-drawer-width), 100vw);
  background: var(--tac-bg); border-left: 1px solid var(--tac-line);
  box-shadow: var(--tac-panel-shadow);
  display: flex; flex-direction: column; overflow: hidden;
  font-size: var(--tac-font-size); line-height: 1.65;
  animation: tac-in-right .22s ease-out;
}
.panel.at-left { right: auto; left: 0; border-left: 0; border-right: 1px solid var(--tac-line); animation-name: tac-in-left; }
.panel.expanded { width: min(var(--tac-drawer-expanded-width), 100vw); }
.panel[hidden] { display: none; }
@keyframes tac-in-right { from { transform: translateX(40px); opacity: .3; } }
@keyframes tac-in-left { from { transform: translateX(-40px); opacity: .3; } }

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

@media ${MOBILE_QUERY} {
  .dock { --size: var(--tac-ball-size-mobile); }
  .expand { display: none; }
  .panel { border: 0; }
}
@media (prefers-reduced-motion: reduce) { .typing i { animation: none; opacity: .6; } .panel { animation: none; } }
`;

export class TainanAidChat extends HTMLElement {
  private messages: ChatMessage[] = [];
  private asked = 0;
  private busy = false;
  private expanded = false;
  /** 按鈕的位置；null 代表沒拖過，用 CSS 的預設位置（右下角） */
  private pos: DockPos | null = null;
  private drag: { id: number; x: number; y: number; moved: boolean } | null = null;
  private justDragged = false;
  private checkTimer = 0;
  private root: ShadowRoot;
  private els!: {
    dock: HTMLElement; ball: HTMLButtonElement; panel: HTMLElement; scrim: HTMLElement; log: HTMLElement;
    form: HTMLFormElement; input: HTMLTextAreaElement; send: HTMLButtonElement; expand: HTMLButtonElement;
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
        <button class="ball" type="button" aria-label="開啟輔具補助問答" aria-expanded="false" title="點一下開啟，按住可以拖曳移動">${ICON_CHAT}<span class="label"></span></button>
        <button class="dismiss" type="button" aria-label="隱藏輔具補助小幫手" title="隱藏小幫手">${ICON_CLOSE}</button>
      </div>
      <div class="scrim" hidden></div>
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
      dock: $(".dock"), ball: $(".ball"), panel: $(".panel"), scrim: $(".scrim"), log: $(".log"),
      form: $("form"), input: $("textarea"), send: $(".send"), expand: $(".expand"),
    };
    if (load(KEY_HIDDEN) === "1") this.style.display = "none";
    this.restorePosition();
    this.els.ball.addEventListener("click", () => {
      if (this.justDragged) return; // 拖曳放開時瀏覽器也會送 click，不要當成開關
      this.toggle();
    });
    this.els.ball.addEventListener("pointerdown", (e) => this.onDragStart(e));
    // 移動與放開聽整個視窗：拖得快時指標會先離開按鈕，按鈕自己收不到
    window.addEventListener("pointermove", (e) => this.onDragMove(e));
    window.addEventListener("pointerup", (e) => this.onDragEnd(e));
    window.addEventListener("pointercancel", (e) => this.onDragEnd(e));
    $(".dismiss").addEventListener("click", () => this.dismiss());
    this.els.expand.addEventListener("click", () => this.setExpanded(!this.expanded));
    $(".close").addEventListener("click", () => this.toggle(false));
    this.els.scrim.addEventListener("click", () => this.toggle(false, false));
    window.addEventListener("resize", () => {
      if (this.pos) this.setPos(this.pos);
      this.scheduleShapeCheck();
    });
    // 捲動（含頁面裡的捲動區塊）、圖片載入完、版面變動時，重新檢查文字按鈕有沒有擋到東西
    window.addEventListener("scroll", () => this.scheduleShapeCheck(), { capture: true, passive: true });
    window.addEventListener("load", () => this.scheduleShapeCheck());
    if (typeof ResizeObserver === "function") {
      new ResizeObserver(() => this.scheduleShapeCheck()).observe(document.documentElement);
    }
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
    // 所以用 composedPath 判斷點的是不是按鈕或面板
    document.addEventListener("pointerdown", (e) => {
      if (!this.els.panel.hidden && !e.composedPath().includes(this)) this.toggle(false, false);
    });
    // 出處連結是回答完才畫上去的，用事件委派統一記錄點擊
    this.els.log.addEventListener("click", (e) => {
      if ((e.target as Element).closest?.(".sources a")) track("aid_chat_source_click");
    });
    this.showWelcome();
    this.updateShape();
  }

  /** refocus：關閉時把焦點移回按鈕（鍵盤操作用）；點外面關閉時不搶走焦點 */
  toggle(open: boolean = this.els.panel.hidden === true, refocus = true): void {
    if (open && this.els.panel.hidden) track("aid_chat_open");
    this.els.panel.hidden = !open;
    this.els.scrim.hidden = !open;
    this.els.dock.classList.toggle("open", open);
    this.els.ball.setAttribute("aria-expanded", String(open));
    this.els.ball.setAttribute("aria-label", open ? "關閉輔具補助問答" : "開啟輔具補助問答");
    if (open) this.els.input.focus();
    else {
      this.updateShape();
      if (refocus) this.els.ball.focus();
    }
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
    this.scrollToEnd();
  }

  private isMobile(): boolean {
    return typeof window.matchMedia === "function"
      ? window.matchMedia(MOBILE_QUERY).matches
      : window.innerWidth <= 640;
  }

  private scheduleShapeCheck(): void {
    if (this.checkTimer) return;
    this.checkTimer = window.setTimeout(() => {
      this.checkTimer = 0;
      this.updateShape();
    }, CHECK_DELAY);
  }

  /**
   * 決定按鈕要用「有字的膠囊」還是「圓球」：
   * 手機一律圓球；電腦版先量出膠囊按鈕會佔的範圍，那個範圍底下有文字、圖片、連結、
   * 按鈕等東西就縮成圓球，空出來了再變回膠囊。
   * 永遠用「膠囊的範圍」判斷，縮成圓球後不會因為範圍變小又馬上變回膠囊而一直閃。
   */
  updateShape(): void {
    const { dock, panel } = this.els;
    if (!panel.hidden || this.drag?.moved) return;
    if (this.isMobile()) {
      dock.classList.remove("wide");
      return;
    }
    const wasWide = dock.classList.contains("wide");
    dock.classList.add("wide");
    const r = this.els.ball.getBoundingClientRect(); // 量膠囊的範圍（還沒畫到畫面上，看不到閃動）
    dock.classList.toggle("wide", !this.covers(r));
    if (wasWide !== dock.classList.contains("wide")) this.clampToViewport();
  }

  /** 這個範圍（外擴一點點）底下有沒有頁面上的東西 */
  private covers(r: DOMRect): boolean {
    if (typeof document.elementsFromPoint !== "function") return false;
    const pad = 4;
    const x0 = r.left - pad, x1 = r.right + pad, y0 = r.top - pad, y1 = r.bottom + pad;
    for (let y = y0; y <= y1; y += SAMPLE_STEP) {
      for (let x = x0; x <= x1; x += SAMPLE_STEP) {
        if (this.contentAt(x, y)) return true;
      }
    }
    return false;
  }

  private contentAt(x: number, y: number): boolean {
    const el = document.elementsFromPoint(x, y).find((e) => e !== this);
    if (!el || el === document.documentElement || el === document.body) return false;
    if (el.closest(CONTENT_SELECTOR)) return true;
    // 文字：只算真的有字的地方，不算卡片、區塊的空白處
    for (const node of Array.from(el.childNodes)) {
      if (node.nodeType !== Node.TEXT_NODE || !node.textContent?.trim()) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      for (const rect of Array.from(range.getClientRects?.() ?? [])) {
        if (x >= rect.left && x <= rect.right && y >= rect.top && y <= rect.bottom) return true;
      }
    }
    return false;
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
      const p = JSON.parse(saved);
      if ((p.side === "left" || p.side === "right") && typeof p.x === "number" && typeof p.bottom === "number") {
        this.setPos(p);
      }
    } catch { /* 存的值壞掉就用預設位置 */ }
  }

  /** 把按鈕放到指定位置：靠哪一側就從那一側算距離，膠囊按鈕會往畫面內側長 */
  private setPos(p: DockPos): void {
    const { dock, panel } = this.els;
    const EDGE = this.cssPx("--tac-edge", 12);
    const w = dock.offsetWidth || 56;
    const h = dock.offsetHeight || 56;
    const clamp = (v: number, size: number, max: number) => Math.max(EDGE, Math.min(v, max - size - EDGE));
    this.pos = { side: p.side, x: clamp(p.x, w, window.innerWidth), bottom: clamp(p.bottom, h, window.innerHeight) };
    const s = dock.style;
    s.left = p.side === "left" ? `${this.pos.x}px` : "auto";
    s.right = p.side === "right" ? `${this.pos.x}px` : "auto";
    s.bottom = `${this.pos.bottom}px`;
    dock.classList.toggle("at-left", p.side === "left");
    panel.classList.toggle("at-left", p.side === "left");
  }

  /** 膠囊和圓球大小不同，換形狀後確認沒有超出視窗 */
  private clampToViewport(): void {
    if (this.pos) this.setPos(this.pos);
  }

  private onDragStart(e: PointerEvent): void {
    if (e.button !== 0) return;
    this.drag = { id: e.pointerId, x: e.clientX, y: e.clientY, moved: false };
  }

  private onDragMove(e: PointerEvent): void {
    const d = this.drag;
    if (!d || d.id !== e.pointerId) return;
    if (!d.moved) {
      if (Math.hypot(e.clientX - d.x, e.clientY - d.y) < DRAG_START) return;
      d.moved = true;
      // 拖曳時一律縮成圓球，圓心跟著指標走
      this.els.dock.classList.remove("wide");
      this.els.dock.classList.add("dragging");
    }
    const size = this.els.dock.offsetWidth || 56;
    const left = e.clientX - size / 2;
    const top = e.clientY - size / 2;
    const side = e.clientX < window.innerWidth / 2 ? "left" : "right";
    this.setPos({
      side,
      x: side === "left" ? left : window.innerWidth - left - size,
      bottom: window.innerHeight - top - size,
    });
  }

  private onDragEnd(e: PointerEvent): void {
    const d = this.drag;
    if (!d || d.id !== e.pointerId) return;
    this.drag = null;
    if (!d.moved) return;
    this.els.dock.classList.remove("dragging");
    if (this.pos) save(KEY_POS, JSON.stringify(this.pos));
    this.updateShape();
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
