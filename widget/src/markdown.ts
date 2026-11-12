/**
 * 把回答裡常見的簡單 Markdown 轉成 HTML：粗體、清單、表格、網址。
 *
 * 安全原則：先把所有文字跳脫成純文字，再只加回我們自己產生的標籤。
 * 模型或使用者就算輸出 <script>，畫面上也只會顯示成文字，不會被執行。
 */

export function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/** 行內格式：粗體與網址。輸入必須已經跳脫過。 */
function inline(escaped: string): string {
  return escaped
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(
      /https?:\/\/[^\s<>「」（）()，。、]+/g,
      (url) => `<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`,
    );
}

function isTableRow(line: string): boolean {
  return /^\s*\|.*\|\s*$/.test(line);
}

function cells(line: string): string[] {
  return line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
}

export function renderMarkdown(text: string): string {
  const lines = escapeHtml(text).split("\n");
  const out: string[] = [];
  let list: "ul" | "ol" | null = null;
  const closeList = () => {
    if (list) out.push(`</${list}>`);
    list = null;
  };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const bullet = line.match(/^\s*[-*]\s+(.*)$/);
    const numbered = line.match(/^\s*\d+[.、]\s*(.*)$/);

    if (isTableRow(line) && i + 1 < lines.length && /^\s*\|[\s|:-]+\|\s*$/.test(lines[i + 1])) {
      closeList();
      const head = cells(line).map((c) => `<th>${inline(c)}</th>`).join("");
      const rows: string[] = [];
      i += 2;
      while (i < lines.length && isTableRow(lines[i])) {
        rows.push(`<tr>${cells(lines[i]).map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`);
        i++;
      }
      i--;
      out.push(`<div class="table"><table><thead><tr>${head}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`);
    } else if (bullet || numbered) {
      const kind = bullet ? "ul" : "ol";
      if (list !== kind) {
        closeList();
        out.push(`<${kind}>`);
        list = kind;
      }
      out.push(`<li>${inline((bullet ?? numbered)![1])}</li>`);
    } else if (line.trim() === "") {
      closeList();
    } else {
      closeList();
      out.push(`<p>${inline(line)}</p>`);
    }
  }
  closeList();
  return out.join("");
}

const SOURCES_HEADING = /^\s*(?:#{1,6}\s*)?(?:\*\*)?\s*出處\s*(?:\*\*)?\s*[:：]?/;
const LIST_ITEM = /^\s*(?:[-*+]|\d+[.)])\s/;

/**
 * 拿掉模型在回答最後自己寫的「出處」段落。
 *
 * 後端會另外送出整理好的出處連結，懸浮球會畫成可點的清單；
 * 兩個都顯示就會重複。只拿掉「出處」那一段（標題、同一行的內容、緊接的清單），
 * 後面的「本回答僅供參考」等段落保留。
 */
export function stripSourcesSection(md: string): string {
  const lines = md.split("\n");
  let start = -1;
  for (let i = lines.length - 1; i >= 0; i--) {
    if (SOURCES_HEADING.test(lines[i])) { start = i; break; }
  }
  if (start === -1) return md;
  let end = start + 1;
  while (end < lines.length) {
    const line = lines[end];
    if (line.trim() === "") {
      const next = lines.slice(end + 1).find((l) => l.trim() !== "");
      if (next === undefined || !LIST_ITEM.test(next)) break;
    } else if (!LIST_ITEM.test(line) && !/^\s{2,}\S/.test(line)) {
      break;
    }
    end++;
  }
  return [...lines.slice(0, start), ...lines.slice(end)].join("\n").replace(/\n{3,}/g, "\n\n").trim();
}

export const SUGGESTION_MARKER = "【相關提問】";

/**
 * 串流中要顯示的回答：遇到「【相關提問】」就停，後面的問題由後端整理好、畫成按鈕。
 * 標記可能被切成好幾段送來（例如先收到「【相關」），結尾是標記開頭的一部分時也先藏起來。
 */
export function visibleAnswer(text: string): string {
  const at = text.indexOf(SUGGESTION_MARKER);
  if (at !== -1) return text.slice(0, at).trimEnd();
  for (let n = SUGGESTION_MARKER.length - 1; n > 0; n--) {
    if (text.endsWith(SUGGESTION_MARKER.slice(0, n))) return text.slice(0, -n);
  }
  return text;
}
