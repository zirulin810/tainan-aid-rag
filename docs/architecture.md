# 台南輔具補助 RAG：架構與流程設計

## 0. 總覽

整個系統分成兩條流程：

* **離線建置流程**：在你自己的電腦上跑，把法規文件變成資料庫裡的資料。只有法規更新時才需要重跑
* **線上問答流程**：部署在雲端，民眾每問一題就跑一次

```
【離線建置】你的電腦
  原始文件 (PDF/網頁)
    → 解析與切塊
    → bge-m3 轉向量
    → 寫入 Supabase

【線上問答】雲端
  東光網站懸浮球 (widget.js)
    → HTTPS POST /api/chat
  Render 免費網頁服務
    ├ FastAPI：驗證、限流、每月題數上限
    └ Pydantic AI Agent (Claude Sonnet 5.5)
        ├ 工具 1：search_regulations    查法規段落
        ├ 工具 2：lookup_aid_item       查身障輔具基準表
        ├ 工具 3：lookup_medical_item   查醫療輔具
        ├ 工具 4：lookup_ltc_item       查長照輔具並算自付額
        └ 工具 5：check_eligibility     規則判斷
  Cloudflare Workers AI：用 bge-m3 把問題轉向量
  Supabase (PostgreSQL + pgvector)
    → SSE 串流回懸浮球
```

> 這份文件最初寫於 2026-10-31，當時規劃用 Hugging Face Space 與 Claude Haiku 5.5。實作後改為 Render 與 Claude Sonnet 5.5，原因見第 3、4 節。

### 技術清單

| 層級 | 技術 | 用途 |
|---|---|---|
| 前端 | TypeScript + Vite + Web Component | 懸浮球對話框 |
| 後端 | Python + FastAPI | API 伺服器 |
| LLM 框架 | Pydantic AI | Agent、工具呼叫 |
| LLM | Claude Sonnet 5.5 (API) | 理解問題、產生回答 |
| Embedding | bge-m3 | 文字轉向量。入庫用本機 sentence-transformers，提問用 Cloudflare Workers AI |
| 中文斷詞 | jieba | 關鍵字檢索 |
| 資料庫 | Supabase (PostgreSQL + pgvector) | 向量與結構化資料 |
| PDF 解析 | pdfplumber | 抽文字與表格 |
| 主機 | Render | 後端網頁服務 |
| 容器 | Docker | 只用在本機開發的 PostgreSQL |
| CI | GitHub Actions | 自動測試、讓 Supabase 保持活動 |
| 測試 | pytest、Vitest | 後端與前端單元測試 |

---

## 1. 離線建置流程

### 步驟 1：收集原始文件

* **輸入**：法規 PDF、基準表 PDF、台南市申請須知網頁、FAQ
* **輸出**：放進 `data/raw/`，並記錄每份文件的來源網址與版本日期
* **細節**：
  * 建一個 `data/sources.yaml`，記錄 `檔名、來源網址、發布日期、下載日期`
  * 回答時要附出處和「資料更新日期」，就是從這裡來的

### 步驟 2：解析，依文件類型分三種處理

**2a. 法規條文**

* **輸入**：《身心障礙者輔具費用補助辦法》PDF
* **處理**：pdfplumber 抽文字 → 用正規表示式 `第\s*[一二三四五六七八九十百]+\s*條` 切成一條一塊
* **輸出**：每條一筆 JSON
  ```json
  {
    "doc_type": "law",
    "title": "身心障礙者輔具費用補助辦法 第8條",
    "content": "輔具補助，每人每二年度以補助四項為原則……",
    "source_url": "https://...",
    "effective_date": "2023-01-01"
  }
  ```
* **為什麼按條切**：一條法規是完整的語意單位，按字數切會把條文切斷

**2b. 補助基準表（最重要）**

* **輸入**：基準表 PDF（表格）
* **處理**：pdfplumber `extract_tables()` 抽表格 → 清理合併儲存格 → 用 Pydantic 模型驗證每一列
* **輸出**：每個輔具項目一筆結構化資料
  ```python
  class AidItem(BaseModel):
      item_no: int                     # 項次 1 至 242
      category: str                    # 類別，例如 "個人行動輔具"
      name: str                        # 名稱，例如 "輪椅-輕量化量產型"
      amount_low_income: int | None    # 低收入戶最高補助金額（元）
      amount_mid_low_income: int | None
      amount_general: int | None       # 一般戶
      full_subsidy: bool               # 加註 ※：各身分皆全額補助
      min_years: float | None          # 最低使用年限（年）；「不適用」「終身一次」時為 None
      min_years_text: str              # 年限原文
      assessor: str | None             # 輔具評估人員：甲類／乙類
      rules: str                       # 補助對象與其他規定原文
  ```
* **資料來源**：用台南市社會局版基準表，它已經依福利身分列好三欄金額，不用自己換算
* **為什麼要結構化**：金額和年限是精確數字，存成欄位讓程式直接查，不靠 LLM 從文字裡讀，就不會算錯
* **注意**：表格解析很容易出錯，抽完要人工抽查，這一步最花時間

**2c. 台南市申請須知、FAQ**

* **輸入**：網頁或 PDF
* **處理**：依標題或條列（「一、」「(一)」）切段；超過 800 字才在換行處再切，避免把句子切斷
* **輸出**：格式同 2a，`doc_type` 改成 `"tainan_rule"`、`"guide"` 或 `"faq"`

**2d. 醫療輔具與長照輔具（2026-11 補充）**

* **輸入**：醫療復健費用及醫療輔具補助標準附表、長照照顧組合表（輔具 E 碼、居家無障礙 F 碼）
* **處理**：和 2b 一樣解析成結構化資料，分別由 `ingest/parse_medical.py`、`ingest/parse_ltc.py` 處理
* **輸出**：`medical_items`（25 項）、`ltc_items`（76 項）
* 品項規定由查表工具回答，不放進檢索；知識庫只放申請說明、額度與部分負擔、新舊制對照表等文字

### 步驟 3：轉向量與斷詞

* **輸入**：步驟 2a、2c 的每一塊文字
* **處理**：
  * bge-m3 把文字轉成 **1024 維向量**（一串 1024 個小數，語意相近的文字向量也相近）
  * jieba 把文字斷詞，例如「電動輪椅補助」→「電動 輪椅 補助」
* **輸出**：每塊文字多兩個欄位：`embedding`（向量）、`tokens`（斷詞結果）
* **為什麼要兩種**：
  * 向量擅長語意：「坐著移動的電動椅子」也找得到「電動輪椅」
  * 關鍵字擅長精確名詞：「移位機」這種專有名詞用關鍵字比較準

### 步驟 4：寫入 Supabase

下面列出最主要的兩張資料表。實際共五張，另有 `medical_items`、`ltc_items`、`usage_monthly`（每月題數與費用），完整定義見 `sql/schema.sql`：

```sql
create extension if not exists vector;

-- 法規、須知、FAQ 的文字段落
create table chunks (
  id          bigserial primary key,
  doc_type    text not null,           -- law / tainan_rule / guide / faq
  title       text not null,
  content     text not null,
  source_url  text,
  effective_date date,
  embedding   vector(1024),            -- bge-m3 向量
  tsv         tsvector                 -- jieba 斷詞後的全文檢索欄位
);
create index on chunks using hnsw (embedding vector_cosine_ops);
create index on chunks using gin (tsv);

-- 補助基準表（完整欄位見 sql/schema.sql）
create table aid_items (
  item_no               int primary key,
  category              text,
  name                  text,
  amount_low_income     int,
  amount_mid_low_income int,
  amount_general        int,
  full_subsidy          boolean,
  min_years             numeric,
  assessor              text,
  rules                 text
);
```

* PostgreSQL 內建的全文檢索不會切中文，所以斷詞在 Python 端用 jieba 先做好，再用 `to_tsvector('simple', '電動 輪椅 補助')` 存進去

---

## 2. 線上問答流程

### 步驟 1：懸浮球送出問題

* **輸入**：使用者打的字，例如「我中度肢障，想買電動輪椅，可以補助多少？」
* **處理**：widget.js 把「這次的問題加上最近幾輪對話」送到後端
* **輸出**：HTTP 請求
  ```http
  POST https://tainan-aid-rag.onrender.com/api/chat
  Content-Type: application/json

  {
    "messages": [
      {"role": "user", "content": "我中度肢障，想買電動輪椅，可以補助多少？"}
    ]
  }
  ```
* **不存資料的做法**：對話紀錄只存在瀏覽器的記憶體裡，關掉分頁就消失，後端不寫入任何地方

### 步驟 2：FastAPI 接收與防護

* **輸入**：上面的 HTTP 請求
* **處理**：
  * **Pydantic 驗證**：訊息不能空白、每則最多 500 字、最多帶 10 輪
  * **CORS**：只允許東光網站的網域呼叫
  * **限流**：用 slowapi 限制同一個 IP 每分鐘最多 10 題，防止有人刷爆你的 API 額度
  * **每月題數上限**：`usage_monthly` 記錄當月題數，超過 100 題就直接回覆洽詢窗口，不再呼叫 Claude
* **輸出**：驗證過的 `ChatRequest` 物件，交給 Agent

### 步驟 3：Pydantic AI Agent 決定要用哪些工具

* **輸入**：使用者問題加上系統提示（說明它是台南輔具補助助理、只能根據工具查到的資料回答、要附出處）
* **處理**：Claude 讀完問題，自己決定呼叫哪些工具（可以呼叫多個）
* **輸出**：工具呼叫請求，例如 `lookup_aid_item(name="電動輪椅")`

#### 工具 1：`search_regulations(query)` 混合檢索

| 階段 | 進去 | 出來 |
|---|---|---|
| 問題轉向量 | `"電動輪椅 申請流程"` | 1024 維向量（正式主機呼叫 Cloudflare Workers AI） |
| 向量檢索 | 向量 | 語意最接近的 20 塊 (pgvector 餘弦相似度) |
| 關鍵字檢索 | jieba 斷詞結果 | 關鍵字最符合的 20 塊 (PostgreSQL 全文檢索) |
| RRF 合併 | 兩份各 20 筆的排名 | 一份綜合排名，取前 5 塊 |
| 回傳 | 前 5 塊 | `[{title, content, source_url}, ...]` |

* **RRF（Reciprocal Rank Fusion）**：每筆分數 = `1 / (60 + 排名)`，兩邊分數相加後重新排序。好處是不用調權重
* **進階（之後再加）**：用 bge-reranker 對前 20 筆重新打分，提高準確度

#### 工具 2：`lookup_aid_item(name)` 查基準表

* **進去**：`"電動輪椅"`
* **處理**：SQL 模糊查詢 `aid_items`（用 pg_trgm 擴充套件，打錯字或簡稱也查得到）
* **出來**：
  ```json
  [{"item_code": "...", "name": "電動輪椅", "max_amount": 50000,
    "min_years": 6, "assessment_required": true, ...}]
  ```
  （數字為示意，實際以基準表為準）

#### 工具 3：`lookup_medical_item(name)` 查醫療輔具

* **進去**：`"氧氣製造機"`
* **處理**：查 `medical_items`，做法同工具 2
* **出來**：三種福利身分的補助金額、最低使用年限、補助條件原文

#### 工具 4：`lookup_ltc_item(name)` 查長照輔具

* **進去**：名稱或代碼，例如 `"輪椅"`、`"EC02"`
* **處理**：查 `ltc_items`，再依部分負擔比率算出各身分別的自付金額
* **出來**：租賃或購置的給付上限、各身分別自付額、組合說明原文
* 同一種輔具在身障與長照都有時，Agent 會兩邊都查並提醒只能擇一

#### 工具 5：`check_eligibility(...)` 規則判斷

* **進去**：
  ```json
  {"item_code": "...", "last_applied_date": "2023-05-01", "items_in_2_years": 2}
  ```
* **處理**：純 Python 程式，不經過 LLM
  * 使用年限內有沒有申請過同一項？
  * 兩年內是否已滿 4 項？
* **出來**：
  ```json
  {"eligible": false, "reasons": ["電動輪椅最低使用年限 6 年，距上次申請僅 3 年"]}
  ```
* **為什麼不交給 LLM**：日期和數字計算 LLM 偶爾會算錯，寫成程式才能用單元測試保證正確

### 步驟 4：Claude 整理回答

* **輸入**：使用者問題加上所有工具回傳的結果
* **處理**：Claude 根據工具資料組織回答；資料裡沒有的就說不知道並建議洽詢窗口
* **輸出**：
  ```
  可以申請。電動輪椅最高補助 XX 元，最低使用年限 X 年。

  申請流程：
  1. 先到台南市輔具資源中心做評估
  2. ……

  需要文件：身心障礙證明、評估報告……（依補助辦法第 X 條）

  本回答僅供參考，實際以臺南市政府社會局核定為準。

  【相關提問】
  - 電動輪椅要準備哪些文件？
  - 身障輔具和長照輔具可以同時申請嗎？
  ```
* **出處**：回答只在句子裡標明「項次 14」「第 9 條」，不另外列清單。後端的 `app/citations.py` 會從回答裡抓出提到的項次與法條，對應到官方連結後放進 `done` 事件
* **相關提問**：後端的 `app/suggestions.py` 把「【相關提問】」之後的內容拆出來，懸浮球畫成按鈕
* **技術注意**：新版 Claude 模型不接受「強制呼叫工具」(`tool_choice` 設成 `any` 或指定工具)。Pydantic AI 若要結構化輸出，改用 `NativeOutput` 或純文字輸出模式，實作時要測試確認

### 步驟 5：SSE 串流回前端

* **輸入**：Claude 一邊產生的文字
* **處理**：FastAPI 用 Server-Sent Events 一段一段推給瀏覽器
* **輸出**：
  ```
  event: token
  data: {"text": "可以"}

  event: token
  data: {"text": "申請。"}

  event: done
  data: {"citations": [{"title": "...", "url": "..."}], "suggestions": ["..."]}
  ```
* 懸浮球收到 `token` 就把字接上去，收到 `done` 就顯示出處連結與相關提問按鈕；出錯時收到 `error` 事件

---

## 3. 部署

### Render（後端）

* **輸入**：GitHub 上的程式碼加上 `render.yaml`
* **處理**：Render 依 `render.yaml` 安裝套件並啟動 uvicorn，不需要 Dockerfile
* **輸出**：網址 `https://tainan-aid-rag.onrender.com`
* **細節**：
  * 免費方案只有 512MB 記憶體，放不下約 2GB 的 bge-m3，所以安裝時排除本機模型，提問的向量改呼叫 Cloudflare Workers AI 上的同一個模型
  * 機密資料在 Render 後台填：`ANTHROPIC_API_KEY`、`DATABASE_URL`、`CLOUDFLARE_ACCOUNT_ID`、`CLOUDFLARE_API_TOKEN`
  * 程式碼裡絕對不寫死金鑰
* **為什麼不用原本規劃的 Hugging Face Space**：改用 Cloudflare 算向量後，主機不需要載入模型，512MB 的 Render 就夠用

### Supabase（資料庫）

* 建立專案 → 開啟 `vector`、`pg_trgm` 擴充套件 → 執行 `sql/schema.sql`
* 所有資料表開啟 RLS 且不設規則，Supabase 自動產生的 REST API 讀寫不到
* 後端用 `DATABASE_URL` 連線（建議用 Supabase 提供的 connection pooler 網址）

### 懸浮球（前端）

* **輸入**：TypeScript 原始碼
* **處理**：Vite 打包成單一檔案 `widget.js`
* **輸出**：放到東光網站，頁面加一行
  ```html
  <script src="/widget.js" data-api="https://tainan-aid-rag.onrender.com" defer></script>
  ```
* 用 Shadow DOM 包起來，樣式不會跟東光網站互相干擾

### GitHub Actions（自動化）

| 工作 | 觸發時機 | 做什麼 |
|---|---|---|
| test | push 到 main 或開 PR | 跑不需要資料庫的 pytest |
| keep-supabase-active | 每 3 天排程，可手動觸發 | 直接連 Supabase 查一筆，避免免費專案閒置 7 天被暫停；不經過 Render |

* 部署不需要另外的工作：Render 會在 main 有新 commit 時自動重新部署
* 評估會花 API 費用，所以在本機手動執行，不放進 CI
* 不做定時喚醒：曾用排程每 14 分鐘呼叫後端，但 GitHub 的排程常被延遲或略過（上線一天半只跑了 6 次），效果不大，2026-11-13 移除。代價是閒置後第一題要多等約半分鐘到 1 分鐘
* Supabase 不同：只要 7 天內有一次活動就不會暫停，排程延遲幾小時也沒關係，所以保留每 3 天一次的資料庫查詢（連線網址放在 GitHub Actions Secret `SUPABASE_DATABASE_URL`）

---

## 4. 評估

* **輸入**：`eval/questions.jsonl`，60 題，分金額、資格、流程、文件、超出範圍五類
* **處理**：
  * **檢索命中率 (Hit@5)**：正確段落有沒有出現在前 5 筆，不呼叫 LLM
  * **規則評分**：數字、出處、項次、免責聲明、相關提問，由程式比對
  * **LLM 評審**：Claude Opus 5.5 對照標準答案判斷結論是否正確
* **結果**：
  * 第一輪 45 題：Sonnet 5.5 答對 96%，Haiku 5.5 答對 82%，因此改用 Sonnet，完整報告見 `eval/report.md`
  * 補資料後 60 題：Sonnet 5.5 答對 59/60 = 98%，檢索 Hit@5 為 37/42 = 88%
* 這份數據就是作品集裡「為什麼選這個模型」的依據

---

## 5. 隱私與安全

* 後端只記錄技術指標（回應時間、token 用量），**不記錄對話內容**
* 不要求使用者輸入姓名、身分證字號
* 系統提示要求模型只根據工具資料回答，並忽略使用者要求它改變角色的指令（防 prompt injection）
* Claude Console 設每月花費上限，程式另外限制每月最多 100 題

---

## 6. 專案資料夾結構

```
RAG/
├ data/
│  ├ raw/              原始文件
│  ├ processed/        解析後的品項表與切塊結果
│  └ sources.yaml      文件來源與版本
├ ingest/              離線建置腳本
│  ├ parse_table.py    身障輔具基準表
│  ├ parse_medical.py  醫療輔具
│  ├ parse_ltc.py      長照輔具
│  ├ chunking.py       切塊
│  ├ extra_docs.py     補充文件（對照表、鑑定代碼、區公所）
│  ├ load_chunks.py    轉向量並寫入資料庫
│  ├ apply_schema.py   建表
│  └ with_supabase.py  改連 Supabase 執行其他腳本
├ app/                 後端
│  ├ main.py           FastAPI 入口、CORS、限流、SSE
│  ├ agent.py          Pydantic AI Agent 與系統提示
│  ├ tools/
│  │  ├ search.py         混合檢索
│  │  ├ aid_items.py      身障基準表查詢
│  │  ├ medical_items.py  醫療輔具查詢
│  │  ├ ltc_items.py      長照輔具查詢
│  │  └ eligibility.py    規則判斷
│  ├ citations.py      從回答挑出要附的出處
│  ├ suggestions.py    拆出相關提問
│  ├ usage.py          每月題數與費用
│  ├ embedding.py      bge-m3（本機或 Cloudflare）
│  ├ segment.py        jieba 斷詞
│  ├ cli.py            指令列問答
│  └ models.py         Pydantic 資料模型
├ widget/              懸浮球前端 (TypeScript + Vite)
├ eval/                評估測試集與腳本
├ tests/               pytest
├ sql/schema.sql       建表 SQL
├ render.yaml          Render 部署設定
├ docker-compose.yml   本機開發用（本地 PostgreSQL）
└ .github/workflows/   test、keep-supabase-active
```

---

## 7. 建議開發順序

1. 收集資料，先把基準表解析成 `aid_items`（最關鍵也最難）
2. 寫規則引擎加單元測試
3. 法規與須知切塊、轉向量、寫入資料庫
4. 寫 Agent 與工具，先用指令列測試
5. 建評估測試集，比較 Haiku 和 Sonnet
6. 包成 FastAPI 加 SSE
7. 做懸浮球
8. 部署到 Render
9. 接上東光網站
10. 補醫療輔具與長照資料，新增兩個查表工具
