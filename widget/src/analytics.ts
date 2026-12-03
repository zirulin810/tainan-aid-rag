/**
 * 使用統計：把事件送進網站本來就有的 Google Analytics 4（gtag）。
 *
 * 只送「發生了什麼事」，不送問題、回答或任何個人資料，維持「對話不會被儲存」。
 * 網站沒有載入 GA4（沒有 window.gtag）時什麼都不做；送失敗也不影響問答。
 *
 * 事件名稱各自獨立，GA4 後台「事件」報表直接就能看到次數與人數，不必另外設定自訂維度。
 */

export type AidChatEvent =
  | "aid_chat_open"             // 打開懸浮球
  | "aid_chat_question"         // 送出問題（打字或點按鈕都算）
  | "aid_chat_starter_click"    // 點歡迎訊息的範例問題
  | "aid_chat_suggestion_click" // 點回答下方的相關提問
  | "aid_chat_source_click"     // 點出處連結
  | "aid_chat_error"            // 回答失敗（網路、限流、服務錯誤）
  | "aid_chat_dismiss";         // 按懸浮球旁的叉叉隱藏小幫手

type Gtag = (command: "event", name: string, params?: Record<string, string | number>) => void;

export function track(event: AidChatEvent, params: Record<string, string | number> = {}): void {
  const gtag = (window as unknown as { gtag?: Gtag }).gtag;
  if (typeof gtag !== "function") return;
  try {
    gtag("event", event, params);
  } catch {
    // 統計失敗不影響問答
  }
}
