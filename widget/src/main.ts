/**
 * widget.js 的進入點。網站只要加一行：
 *   <script src="widget.js" data-api="https://後端網址" defer></script>
 * 就會在頁面右下角出現懸浮球。
 */

import { TainanAidChat } from "./widget";

const TAG = "tainan-aid-chat";

if (!customElements.get(TAG)) customElements.define(TAG, TainanAidChat);

const script = document.currentScript as HTMLScriptElement | null;
const api = script?.dataset.api;

function mount(): void {
  if (!api || document.querySelector(TAG)) return;
  const el = document.createElement(TAG);
  el.setAttribute("api", api);
  document.body.append(el);
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
else mount();
