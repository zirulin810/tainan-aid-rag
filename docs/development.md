# 開發手冊

本機開發、匯入資料、評估與部署的完整指令。專案介紹見 [README](../README.md)。

* 架構與流程：[architecture.md](architecture.md)
* 技術名詞教學：[learning-guide.md](learning-guide.md)
* 原始資料來源：[data/sources.yaml](../data/sources.yaml)

## 本機開發

需要：Python 3.12、[uv](https://docs.astral.sh/uv/)、Docker Desktop（要先開著）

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

* `uv sync`：建立虛擬環境並安裝套件
* `docker compose up -d --wait`：在背景啟動 PostgreSQL + pgvector，等到可以連線才結束；第一次啟動會自動執行 `sql/schema.sql` 建表
* `uv run pytest`：跑全部測試；資料庫沒開時，資料庫相關測試會自動略過

### 匯入資料

```bash
uv run python -m ingest.parse_table
```

* 解析 `data/raw/tainan/` 的台南市版補助基準表，產出 `data/processed/aid_items.json` 並寫入資料庫
* 驗證失敗的列寫在 `data/processed/aid_items_errors.json`
* 可重複執行，不會產生重複資料；加 `--skip-db` 只產出 JSON

```bash
uv run python -m ingest.parse_medical
uv run python -m ingest.parse_ltc
```

* 醫療輔具補助標準（衛生局，25 項）寫入 `medical_items`；長照照顧組合表的輔具 E 碼與居家無障礙 F 碼（76 項）寫入 `ltc_items`
* 這兩份的品項由查表工具回答，不放進檢索；知識庫只放衛生局申請說明、長照額度與部分負擔、對照表等文字

```bash
uv run python -m ingest.load_chunks
```

* 把法規、台南市要點、申請說明、基準表規定切塊，用 bge-m3 轉向量、jieba 斷詞後寫入 `chunks`
* 要先跑上一個指令；第一次執行會下載 bge-m3 模型（約 2GB）
* 每次整批取代，可重複執行；加 `--dry-run` 只切塊並輸出 `data/processed/chunks.json` 供檢查

### 指令列問答

```bash
uv run python -m app.cli
```

* 要先在 `.env` 填 `ANTHROPIC_API_KEY`，模型是 Claude Sonnet 5.5（評估結果見 `eval/report.md`），按用量計費
* 每月最多回答 100 題（`.env` 的 `MONTHLY_QUESTION_LIMIT` 可改），超過就回覆洽詢窗口，不再呼叫 Claude；只記題數與費用，不記內容
* Agent 有五個工具：`search_regulations`（混合檢索）、`lookup_aid_item`（查身障基準表）、`lookup_medical_item`（查醫療輔具）、`lookup_ltc_item`（查長照 E、F 碼並算自付額）、`check_eligibility`（規則判斷）
* 回答最後附「【相關提問】」，後端拆出來放進 `done` 事件，懸浮球畫成按鈕
* 對話只存在記憶體，結束程式就消失

### 後端 API

```bash
uv run uvicorn app.main:app --port 8000
```

* `POST /api/chat`：body 為 `{"messages": [{"role": "user", "content": "問題"}]}`，用 SSE 串流回傳 `token`、`done`（附出處與相關提問）或 `error` 事件
* `GET /api/ping`：查一次資料庫，給 GitHub Actions 定時喚醒用
* `GET /api/health`：健康檢查
* 防護：民眾每則最多 500 字、最多 10 輪；CORS 只允許 `ALLOWED_ORIGINS`；同一 IP 每分鐘 10 題；每月題數上限
* 日誌只記延遲、token 數與費用，不記對話內容

### 向量算法

* 預設 `EMBEDDING_BACKEND=local`：本機載入 bge-m3（約 2GB）。入庫一定用這個
* 正式主機記憶體只有 512MB，設 `EMBEDDING_BACKEND=cloudflare`，提問改呼叫 Cloudflare Workers AI 上的同一個 bge-m3；需要 `CLOUDFLARE_ACCOUNT_ID`、`CLOUDFLARE_API_TOKEN`
* 正式主機安裝時排除本機模型：`uv sync --frozen --no-default-groups`。實測 Linux 容器啟動後約 240MB，最高 286MB
* 換算法前先確認兩邊向量一致：`uv run python -m eval.compare_embeddings`

### 懸浮球（前端）

```bash
cd widget
npm install
npm run dev       # 開發頁 http://localhost:5173，直接載入原始碼
npm test          # 單元測試
npm run build     # 打包成 dist/widget.js
npm run preview   # 打包後的嵌入測試頁 http://localhost:5173/demo.html
```

* 嵌入方式：網站加一行 `<script src="widget.js" data-api="後端網址" defer></script>`
* Web Component 加 Shadow DOM，網站的樣式不會影響懸浮球，懸浮球也不會影響網站
* 對話只存在瀏覽器記憶體，重新整理就消失

### 評估

```bash
uv run python -m eval.retrieval --compare
```

* 測試題在 `eval/questions.jsonl`（由 `eval/build_questions.py` 產生），共 60 題，分金額、資格、流程、文件、超出範圍五類；含醫療輔具、長照、對照表等 15 題
* 每題都附上依據，`tests/test_eval_set.py` 會逐一對照原始資料
* 這個指令計算檢索的 Hit@5，不呼叫 LLM，不花錢

### 常用指令

| 要做的事 | 指令 |
|---|---|
| 只跑不需要資料庫的測試 | `uv run pytest -m "not integration"` |
| 停止資料庫（保留資料） | `docker compose stop` |
| 改了 `sql/schema.sql` 要重建 | `docker compose down -v` 再 `docker compose up -d --wait` |
| 進資料庫下 SQL | `docker compose exec db psql -U rag -d rag` |

> `down -v` 會刪掉資料庫裡所有資料，之後要重新匯入。

## 部署

* 架構：Render 免費網頁服務跑後端，Supabase 放資料，Cloudflare Workers AI 算提問的向量
* Render 設定都在 `render.yaml`（Blueprint）；金鑰標 `sync: false`，建立服務時在 Render 填，不進 repo
* 匯入 Supabase：`.env` 放 `SUPABASE_DATABASE_URL`，再依序執行

```bash
uv run python -m ingest.with_supabase ingest.apply_schema
uv run python -m ingest.with_supabase ingest.parse_table
uv run python -m ingest.with_supabase ingest.parse_medical
uv run python -m ingest.with_supabase ingest.parse_ltc
uv run python -m ingest.with_supabase ingest.load_chunks
uv run python -m ingest.with_supabase eval.retrieval --compare
```

* `ingest.with_supabase` 只是把 `DATABASE_URL` 換成 Supabase 的網址再執行後面的模組，網址不會印出
* 所有資料表都開了 RLS 且不設規則，Supabase 自動產生的 REST API 讀寫不到；後端用擁有者帳號直連，不受影響

## 資料夾結構

```
app/          後端（FastAPI、Agent、工具）
  tools/      Agent 可呼叫的工具
widget/       懸浮球前端（TypeScript、Vite、Web Component）
ingest/       離線建置：解析文件、切塊、轉向量、寫入資料庫
eval/         測試題、檢索評估、回答評估與報告
data/raw/     原始法規與表單
data/processed/  解析後的品項表與切塊結果
sql/          建表 SQL
tests/        pytest
docs/         設計文件
```
