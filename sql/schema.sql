-- 本機 docker compose 第一次啟動（資料庫是空的）時會自動執行這個檔案。
-- 改了這裡要重建：docker compose down -v && docker compose up -d

create extension if not exists vector;   -- pgvector：向量型別與相似度查詢
create extension if not exists pg_trgm;  -- 三元組模糊比對：輔具名稱打錯字或簡稱也查得到

-- 法規、申請須知、FAQ 的文字段落（RAG 檢索用）
create table if not exists chunks (
    id             bigserial primary key,
    doc_type       text not null,            -- law / tainan_rule / guide / faq
    title          text not null,            -- 例：身心障礙者輔具費用補助辦法 第7條
    content        text not null,
    source_url     text,
    effective_date date,
    embedding      vector(1024),             -- bge-m3 向量
    tsv            tsvector                  -- jieba 斷詞後的全文檢索欄位
);
create index if not exists chunks_embedding_idx on chunks using hnsw (embedding vector_cosine_ops);
create index if not exists chunks_tsv_idx on chunks using gin (tsv);

-- 輔具費用補助基準表（台南市社會局版，含三種福利身分的金額）
create table if not exists aid_items (
    item_no                integer primary key,  -- 項次 1 至 242
    category               text not null,        -- 例：個人行動輔具
    name                   text not null,        -- 例：輪椅-輕量化量產型
    amount_low_income      integer,              -- 低收入戶最高補助金額（元）
    amount_mid_low_income  integer,              -- 中低收入戶
    amount_general         integer,              -- 一般戶
    full_subsidy           boolean not null default false,  -- 基準表加註 ※：各身分皆全額補助
    min_years              numeric,              -- 最低使用年限（年）；非數字時為 null
    min_years_text         text not null,        -- 年限原文，例如 3、不適用、終身一次
    assessor               text,                 -- 輔具評估人員：甲類／乙類／不需評估
    rules                  text                  -- 補助相關規定（補助對象、其他規定）原文
);
create index if not exists aid_items_name_trgm_idx on aid_items using gin (name gin_trgm_ops);

-- 醫療復健費用及醫療輔具補助標準（衛生局受理：抽痰機、氧氣製造機、呼吸器、壓力衣等）
create table if not exists medical_items (
    section                text not null,        -- 醫療復健費用／醫療輔具
    no                     integer not null,     -- 段落內的編碼
    name                   text not null,
    amount_low_income      integer not null,
    amount_mid_low_income  integer not null,
    amount_general         integer not null,
    min_years              numeric,              -- 「6個月」存 0.5
    min_years_text         text not null,
    rules                  text not null,        -- 補助條件原文
    primary key (section, no)
);
create index if not exists medical_items_name_trgm_idx on medical_items using gin (name gin_trgm_ops);

-- 長照照顧組合表的輔具（E 碼）與居家無障礙（F 碼）
create table if not exists ltc_items (
    code        text primary key,                -- 例：EC02
    name        text not null,
    payment     text not null,                   -- 限購置／限租賃／可租賃可購置
    rent_limit  integer,                         -- 每月租賃給付上限（元）
    buy_limit   integer,                         -- 購置給付上限（元）
    min_years   numeric,                         -- 購置最低使用年限
    group2      boolean not null,                -- 是否屬於第二組給付項目
    rules       text not null                    -- 組合內容及說明原文
);
create index if not exists ltc_items_name_trgm_idx on ltc_items using gin (name gin_trgm_ops);

-- 每月用量：只記題數與費用，不記任何對話內容
create table if not exists usage_monthly (
    month       text primary key,               -- 例：2026-11（臺灣時間）
    questions   integer not null default 0,     -- 已回答的題數
    cost_usd    numeric not null default 0      -- Claude API 費用估算（美元）
);

-- Supabase 會把 public 的資料表自動開放成 REST API。打開 RLS 又不設規則，API 就讀寫不到；
-- 後端用資料表擁有者的帳號直連，不受 RLS 限制
alter table chunks enable row level security;
alter table aid_items enable row level security;
alter table usage_monthly enable row level security;
alter table medical_items enable row level security;
alter table ltc_items enable row level security;
