import { describe, expect, it } from "vitest";
import { renderMarkdown } from "../src/markdown";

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
