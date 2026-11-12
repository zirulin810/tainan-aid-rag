import { describe, expect, it } from "vitest";
import { renderMarkdown, stripSourcesSection, visibleAnswer } from "../src/markdown";

describe("Markdown 轉 HTML", () => {
  it("粗體與段落", () => {
    expect(renderMarkdown("**最高 25,000 元**")).toBe("<p><strong>最高 25,000 元</strong></p>");
  });

  it("項目清單與編號清單", () => {
    const html = renderMarkdown("- 甲\n- 乙\n\n1. 第一步\n2. 第二步");
    expect(html).toBe("<ul><li>甲</li><li>乙</li></ul><ol><li>第一步</li><li>第二步</li></ol>");
  });

  it("網址變成連結，且在新分頁開啟", () => {
    const html = renderMarkdown("出處：https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=D0050060");
    expect(html).toContain(
      '<a href="https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=D0050060" target="_blank" rel="noopener noreferrer">',
    );
  });

  it("網址後面的中文標點不算在網址裡", () => {
    expect(renderMarkdown("見 https://a.tw/x。")).toContain('href="https://a.tw/x"');
  });

  it("表格", () => {
    const html = renderMarkdown("| 身分 | 金額 |\n|---|---|\n| 一般戶 | 25,000 |");
    expect(html).toContain("<th>身分</th>");
    expect(html).toContain("<td>25,000</td>");
  });

  it("HTML 一律當成文字顯示，不會被執行", () => {
    const html = renderMarkdown('<img src=x onerror="alert(1)"> **<script>alert(1)</script>**');
    expect(html).not.toContain("<img");
    expect(html).not.toContain("<script");
    expect(html).toContain("&lt;script&gt;");
  });

  it("不接受 javascript: 連結", () => {
    expect(renderMarkdown("javascript:alert(1)")).not.toContain("<a");
  });
});

describe("拿掉模型自己寫的出處段落", () => {
  const TAIL = "本回答僅供參考，實際以臺南市政府社會局核定為準。";

  it("單行的「出處：…」", () => {
    const md = `最高 5 萬元。\n\n出處：基準表項次 14、15。\n\n${TAIL}`;
    expect(stripSourcesSection(md)).toBe(`最高 5 萬元。\n\n${TAIL}`);
  });

  it("標題加清單，後面的提醒保留", () => {
    const md = `要先申請。\n\n**出處**\n- 補助辦法 第 9 條：https://law.moj.gov.tw/x\n- 應備文件：https://sab.tainan.gov.tw/y\n\n${TAIL}`;
    expect(stripSourcesSection(md)).toBe(`要先申請。\n\n${TAIL}`);
  });

  it("Markdown 標題形式，而且在最後", () => {
    const md = "要先申請。\n\n## 出處\n- 補助辦法 第 9 條\n- 申請流程";
    expect(stripSourcesSection(md)).toBe("要先申請。");
  });

  it("標題和清單之間有空行", () => {
    const md = `內容\n\n出處：\n\n- 第 9 條\n- 第 14 條\n\n${TAIL}`;
    expect(stripSourcesSection(md)).toBe(`內容\n\n${TAIL}`);
  });

  it("沒有出處段落就原樣傳回", () => {
    const md = `- 基礎型：5 萬元\n- 進階型：6 萬元\n\n${TAIL}`;
    expect(stripSourcesSection(md)).toBe(md);
  });
});

describe("串流時藏起相關提問", () => {
  it("遇到標記就停", () => {
    expect(visibleAnswer("回答內容\n\n【相關提問】\n- 問題一？")).toBe("回答內容");
  });

  it("標記只收到一半時先藏起來", () => {
    expect(visibleAnswer("回答內容\n\n【相關")).toBe("回答內容\n\n");
    expect(visibleAnswer("回答內容【")).toBe("回答內容");
  });

  it("沒有標記就原樣", () => {
    expect(visibleAnswer("最高【5 萬元】")).toBe("最高【5 萬元】");
  });
});
