# 台南輔具補助問答助理

民眾在網站上點開懸浮球，用白話問臺南市的輔具補助，就能得到附法規出處的金額、資格與申請步驟。

* 對象：身心障礙者、長照需求者與家屬
* 範圍：身障輔具（社會局）、醫療輔具（衛生局）、長照輔具（長照管理中心）三套制度
* 做法：RAG 加上 Agent 工具呼叫，金額與資格由程式查表和計算，不讓 LLM 自己推

## 展示

* 線上試用：[東光網站](https://dongguang-medical.com) 右下角的懸浮球
* 後端使用免費主機，閒置後第一次提問可能要等約 1 分鐘喚醒

![懸浮球嵌入東光網站的畫面](docs/images/demo.jpg)

| 回答附金額與項次 | 出處連結與相關提問 |
|---|---|
| ![回答開頭](docs/images/demo-answer.png) | ![出處與相關提問](docs/images/demo-citations.png) |

## 功能特色

* **回答附出處**：每個金額與規定都標明項次或法條，並附上官方連結
* **金額不出錯**：補助金額、使用年限、自付額直接查結構化資料表，共 343 個品項
* **資格用規則判斷**：「每二年度最多 4 項」「使用年限未滿」這類條件由 Python 規則計算
* **三套制度一起比較**：同一種輔具（例如輪椅）在身障與長照都有時，會兩邊都查並提醒只能擇一
* **相關提問按鈕**：每次回答後列出 2 到 3 個可以接著問的問題
* **不儲存對話**：只記題數與費用，對話內容不落地

## 架構

```mermaid
flowchart LR
  subgraph 離線建置
    A[法規 PDF 與網頁] --> B[解析與切塊]
    B --> C[bge-m3 轉向量<br>jieba 斷詞]
  end

  subgraph 線上問答
    W[懸浮球 widget.js] -->|POST /api/chat| F[FastAPI<br>限流與題數上限]
    F --> G[Pydantic AI Agent<br>Claude Sonnet 5.5]
    G --> T1[混合檢索]
    G --> T2[查品項表]
    G --> T3[資格規則]
    G -->|SSE 串流| W
  end

  C --> D[(PostgreSQL<br>pgvector)]
  T1 --> D
  T2 --> D
```

* **離線建置**：在本機把法規文件解析成 577 個段落與三張品項表，寫入資料庫。法規更新時才重跑
* **線上問答**：Agent 依問題決定呼叫哪些工具，再把查到的資料整理成白話回答
* 詳細流程見 [docs/architecture.md](docs/architecture.md)

Agent 的五個工具：

| 工具 | 用途 |
|---|---|
| `search_regulations` | 混合檢索法規、申請說明、窗口資訊 |
| `lookup_aid_item` | 查身障輔具補助基準表（242 項） |
| `lookup_medical_item` | 查醫療輔具補助標準（25 項） |
| `lookup_ltc_item` | 查長照輔具與居家無障礙（76 項），並算出自付額 |
| `check_eligibility` | 依規則判斷能不能申請、最早何時可再申請 |

## 技術棧

| 層級 | 技術 | 用途 |
|---|---|---|
| 前端 | TypeScript、Vite、Web Component | 懸浮球對話框，用 Shadow DOM 隔離樣式 |
| 後端 | Python、FastAPI | API、SSE 串流、限流 |
| Agent 框架 | Pydantic AI | Agent 與工具呼叫 |
| LLM | Claude Sonnet 5.5 | 理解問題、產生回答 |
| Embedding | bge-m3 | 文字轉向量（入庫用本機，提問用 Cloudflare Workers AI） |
| 關鍵字檢索 | jieba、PostgreSQL 全文檢索 | 中文斷詞與關鍵字比對 |
| 資料庫 | PostgreSQL、pgvector（Supabase） | 向量與結構化資料 |
| 文件解析 | pdfplumber | 抽出 PDF 的文字與表格 |
| 部署 | Render、Supabase、Cloudflare | 全部使用免費方案 |
| 自動化 | GitHub Actions | push 時自動測試、定期查資料庫讓 Supabase 不暫停 |
| 測試 | pytest、Vitest | 後端與前端單元測試 |

## 評估結果

用 60 題測試題讓 Agent 實際回答，再由 Claude Opus 5.5 對照標準答案評分。題目分金額、資格、流程、文件、超出範圍五類。

| 指標 | 結果 |
|---|---|
| 結論正確（LLM 評審） | 59/60 = 98% |
| 出處正確 | 43/44 = 98% |
| 項次正確 | 17/17 = 100% |
| 數字正確 | 29/32 = 91% |
| 有免責聲明 | 60/60 = 100% |
| 檢索 Hit@5 | 37/42 = 88% |
| 平均每題成本 | 約 0.03 美元 |
| 平均每題秒數 | 約 8 秒 |

* 唯一答錯的題目：社會局審核天數，回答了中央法規的 10 日，沒找到臺南市說明的 3 日
* 模型比較（第一輪 45 題）：Sonnet 5.5 答對 96%，Haiku 5.5 答對 82%
* 第一輪的完整報告與錯誤分析見 [eval/report.md](eval/report.md)

## 設計取捨

* **金額與資格不交給 LLM**
  * 補助金額答錯會讓民眾白跑一趟，所以品項做成資料表，資格做成 Python 規則
  * LLM 只負責判斷要查什麼，以及把結果講成白話
* **混合檢索，不只用向量**
  * 法規問題常帶有「第 9 條」「項次 14」這類精確字眼，向量檢索容易漏掉
  * 向量與關鍵字各取 20 筆，再用 RRF 合併排名
* **選 Sonnet 而不是 Haiku**
  * Haiku 便宜約 18 倍，但檢索第一次沒找到時容易直接放棄
  * 這個場景答錯的代價高，所以選正確率高的模型，再用題數上限控制花費
* **在 512MB 的免費主機上跑**
  * bge-m3 模型約 2GB，放不進主機
  * 入庫時用本機模型，提問時改呼叫 Cloudflare Workers AI 上的同一個模型，主機實測約 240MB
* **出處由程式附上**
  * 不讓 LLM 自己列參考資料，改由程式從回答裡抓出提到的項次與法條，再對應到官方連結
* **成本與濫用防護**
  * 每月最多回答 100 題、同一 IP 每分鐘 10 題、每則 500 字、最多 10 輪、CORS 限定網域

## 快速開始

需要 Python 3.12、[uv](https://docs.astral.sh/uv/)、Docker Desktop。

```bash
uv sync
```

```bash
copy .env.example .env
```

```bash
docker compose up -d --wait
```

```bash
uv run pytest
```

* 匯入資料、啟動後端與懸浮球、執行評估的完整指令見 [docs/development.md](docs/development.md)
* 實際問答需要在 `.env` 填入 `ANTHROPIC_API_KEY`

## 資料夾結構

```
app/          後端（FastAPI、Agent、工具）
widget/       懸浮球前端
ingest/       離線建置：解析、切塊、轉向量、寫入資料庫
eval/         測試題與評估
data/         原始法規與解析結果
sql/          建表 SQL
tests/        pytest
docs/         設計文件與開發手冊
```

## 部署

* 後端：Render 免費網頁服務，設定在 [render.yaml](render.yaml)
* 資料庫：Supabase，所有資料表開啟 RLS，只有後端能直連
* 向量：Cloudflare Workers AI
* 前端：打包成單一 `widget.js`，網站加一行 `<script>` 就能嵌入
* 休眠：Render 免費主機閒置 15 分鐘會睡著，下一題要多等約半分鐘到 1 分鐘。曾用 GitHub Actions 排程定時喚醒，但排程常被延遲或略過，已移除
* Supabase 免費專案閒置 1 週會暫停：GitHub Actions 每 3 天直接查一次資料庫避免暫停（要在 repo 的 Actions Secrets 設 `SUPABASE_DATABASE_URL`）
* 步驟見 [docs/development.md](docs/development.md#部署)

## 資料來源與免責聲明

* 資料來自全國法規資料庫、臺南市政府社會局、衛生局與輔具資源中心的公開文件，清單與版本日期見 [data/sources.yaml](data/sources.yaml)
* 資料下載日期為 2026-10-31，之後的法規修正不會自動反映
* 回答僅供參考，實際補助以臺南市政府各主管機關核定為準

## 延伸閱讀

* [docs/architecture.md](docs/architecture.md)：架構與流程設計
* [docs/learning-guide.md](docs/learning-guide.md)：技術名詞教學
* [docs/development.md](docs/development.md)：開發手冊
