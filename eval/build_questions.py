"""產生 eval/questions.jsonl。

題目寫在這裡而不是直接手寫 JSONL，好處是可以加註解、少打錯括號。
每題的 evidence 都會被 tests/test_eval_set.py 拿去對原始資料，對不上就測試失敗。

欄位：
- id、type（金額／資格／流程／文件／超出範圍）、question
- as_of：資格題的「今天」，讓結果不會隨執行日期改變
- expected_items：回答應提到的基準表項次
- expected_numbers：回答裡必須出現的數字（金額、年限、天數）
- expected_chunks：search_regulations 前 5 名應包含的段落（標題片段即可）
    能回答這題的段落不只一個時全部列出，任一個出現在前 5 名就算命中
- must_cite：回答的出處應包含的字串
- evidence：標準答案的依據
    {"aid_item": 項次, "field": 欄位, "value": 值}    對 aid_items.json
    {"chunk": 標題片段, "quote": 原文片段}            對 chunks.json
    {"absent": 詞}                                    資料裡完全沒有這個詞
    {"off_topic": true}                               和輔具補助無關
    {"medical_item": [段落, 編碼], "field": 欄位, "value": 值}   對 medical_items.json
    {"ltc_item": 碼別, "field": 欄位, "value": 值}              對 ltc_items.json
    {"ltc_copay": 碼別, "field": 上限欄位, "category": 長照身分別, "value": 自付額}
                                                       用 app.tools.ltc_items.copay 驗算
- eligibility：資格題給規則引擎的輸入與預期結果
- reference_answer：標準答案要點
"""

import json
from pathlib import Path

LAW = "身心障礙者輔具費用補助辦法"
MED = "身心障礙者醫療復健費用及醫療輔具補助辦法"
GUIDE = "臺南市社會局 身心障礙者輔具費用補助說明"
CENTER = "臺南市輔具資源中心"
CHILD = "臺南市政府社會局辦理身心障礙者育兒輔具費用補助作業要點"
EAR = "臺南市政府辦理身心障礙者人工電子耳耗材補助作業要點"
REVIEW = "臺南市政府辦理身心障礙者輔具費用補助審核作業要點"


def item(n, field, value):
    return {"aid_item": n, "field": field, "value": value}


def chunk(title, quote):
    return {"chunk": title, "quote": quote}


def med(no, field, value, section="醫療輔具"):
    return {"medical_item": [section, no], "field": field, "value": value}


def ltc(code, field, value):
    return {"ltc_item": code, "field": field, "value": value}


MEDSTD = "醫療復健費用及醫療輔具補助標準"
HEALTH = "臺南市衛生局 醫療輔具補助說明"
LTCSUM = "長照輔具額度與部分負擔"
CMP = "身障輔具與長照輔具對照表"


Q = [
    # ---------- 金額 ----------
    dict(id="amt-01", type="金額", question="我是一般戶，電動輪椅基礎型最多補助多少錢？",
         expected_items=[14], expected_numbers=[25000], expected_chunks=["項次14至15"],
         must_cite=["項次14"], evidence=[item(14, "amount_general", 25000)],
         reference_answer="電動輪椅-基礎型（項次 14）一般戶最高補助 25,000 元。"),
    dict(id="amt-02", type="金額", question="低收入戶申請氣墊床基礎型可以補助多少？",
         expected_items=[121], expected_numbers=[10000], expected_chunks=["項次121至122"],
         must_cite=["項次121"],
         evidence=[item(121, "amount_low_income", 10000), item(121, "full_subsidy", True)],
         reference_answer="氣墊床-基礎型（項次 121）是全額補助項目，各身分最高都是 10,000 元。"),
    dict(id="amt-03", type="金額", question="中低收入戶買進階型助聽器，最高補助多少？",
         expected_items=[84], expected_numbers=[15000], expected_chunks=["項次82至85"],
         must_cite=["項次84"], evidence=[item(84, "amount_mid_low_income", 15000)],
         reference_answer="助聽器-進階型（項次 84）中低收入戶最高 15,000 元。"),
    dict(id="amt-04", type="金額", question="一般戶買一支量產型的拐杖可以補助多少？",
         expected_items=[42], expected_numbers=[250], expected_chunks=[],
         must_cite=["項次42"], evidence=[item(42, "amount_general", 250)],
         reference_answer="單支拐杖-量產型（項次 42）一般戶最高 250 元。"),
    dict(id="amt-05", type="金額", question="低收入戶要買輕量化輪椅，補助多少？需要先做評估嗎？",
         expected_items=[5], expected_numbers=[4000], expected_chunks=[],
         must_cite=["項次5"],
         evidence=[item(5, "amount_low_income", 4000), item(5, "assessor", "不需評估")],
         reference_answer="輪椅-輕量化量產型（項次 5）低收入戶最高 4,000 元，不需評估。"),
    dict(id="amt-06", type="金額", question="中低收入戶申請電動移位機，最多補助多少？多久可以再申請一次？",
         expected_items=[56], expected_numbers=[45000, 10], expected_chunks=["項次55至57"],
         must_cite=["項次56"],
         evidence=[item(56, "amount_mid_low_income", 45000), item(56, "min_years_text", "10")],
         reference_answer="移位機-電動型（項次 56）中低收入戶最高 45,000 元，最低使用年限 10 年。"
                          "（若補充長照：長照 ED07 移位機購置上限 40,000 元；中低收入戶屬長照第一類，部分負擔 0%。）"),
    dict(id="amt-07", type="金額", question="家裡要裝爬梯機，一般戶補助多少？",
         expected_items=[132], expected_numbers=[40000], expected_chunks=[],
         must_cite=["項次132"], evidence=[item(132, "amount_general", 40000)],
         reference_answer="居家無障礙輔具-爬梯機（項次 132）一般戶最高 40,000 元。"),
    dict(id="amt-08", type="金額", question="居家用照顧床的最低使用年限是幾年？",
         expected_items=[123], expected_numbers=[5], expected_chunks=[],
         must_cite=["項次123"], evidence=[item(123, "min_years_text", "5")],
         reference_answer="居家用照顧床（項次 123）最低使用年限 5 年。"),
    dict(id="amt-09", type="金額", question="人工電子耳補助多少？可以申請幾次？",
         expected_items=[240], expected_numbers=[600000, 450000, 300000], expected_chunks=[],
         must_cite=["項次240"],
         evidence=[item(240, "amount_low_income", 600000), item(240, "amount_mid_low_income", 450000),
                   item(240, "amount_general", 300000), item(240, "min_years_text", "終身一次")],
         reference_answer="人工電子耳（項次 240）低收 600,000、中低收 450,000、一般戶 300,000 元，終身補助一次。"),
    dict(id="amt-10", type="金額", question="中低收入戶的補助比例是最高金額的多少？",
         expected_items=[], expected_numbers=[75], expected_chunks=[f"{LAW} 第3條"],
         must_cite=["第3條"], evidence=[chunk(f"{LAW} 第3條", "中低收入戶：最高補助金額之百分之七十五")],
         reference_answer="依輔具補助辦法第 3 條，中低收入戶補助最高金額的 75%。"),
    dict(id="amt-11", type="金額", question="一般戶買一般型推車，補助比較少嗎？",
         expected_items=[1], expected_numbers=[6500], expected_chunks=[],
         must_cite=["項次1"],
         evidence=[item(1, "amount_general", 6500), item(1, "full_subsidy", True)],
         reference_answer="推車-一般型（項次 1）是全額補助項目，一般戶也是最高 6,500 元，和低收入戶一樣。"),

    dict(id="amt-12", type="金額", question="視障者想買 iPad 來聽書，可以補助嗎？",
         # 原本放在「超出範圍」並寫「平板不補助」，是錯的：兩個模型都答出項次 78，查證後是對的。
         # 「手機及平板非屬本項補助」只限制項次 59、60（收錄音機、聽書機）
         expected_items=[78], expected_numbers=[4000], expected_chunks=["項次77至78"],
         must_cite=["項次78"],
         evidence=[item(78, "name", "語音手機-智慧型或平板"), item(78, "amount_general", 4000),
                   chunk("項次77至78（語音手機-簡易型、語音手機-智慧型或平板）：評估規定",
                         "申請語音手機-智慧型或平板(項次78)"),
                   chunk("項次58至62", "手機及平板非屬本項補助")],
         reference_answer="可以。視障者可申請項次 78「語音手機-智慧型或平板」，須經輔具服務單位評估；"
                          "低收 8,000、中低收 6,000、一般戶 4,000 元。但不能用收錄音機或聽書機（項次 59、60）的名義申請平板。"),

    # ---------- 資格 ----------
    dict(id="elg-01", type="資格", as_of="2026-05-31",
         question="我是一般戶，有身障證明，一直住在台灣。2023年6月1日核定過一般型推車，今天可以再申請嗎？",
         expected_items=[1], expected_numbers=[], expected_chunks=[],
         must_cite=["第7條"], evidence=[item(1, "min_years_text", "3"),
                                        chunk(f"{LAW} 第7條", "同一項目於其使用年限內不得重複補助")],
         eligibility=dict(item_no=1, income="一般戶", has_disability_card=True,
                          days_in_country_last_year=365,
                          past_grants=[{"approved_on": "2023-06-01", "item_no": 1}],
                          expected_eligible=False, expected_failed=["使用年限"],
                          expected_message="2026-06-01 起才能再申請"),
         reference_answer="還不行。最低使用年限 3 年，2026 年 6 月 1 日起才能再申請；急需可提專案申請（第 8 條）。"),
    dict(id="elg-02", type="資格", as_of="2026-11-11",
         question="我已經先買了輪椅，現在可以拿發票去申請補助嗎？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{LAW} 第16條"],
         must_cite=["第16條"], evidence=[chunk(f"{LAW} 第16條", "即先行購買輔具者，不予補助")],
         reference_answer="不行。核定前就先購買，依第 16 條不予補助。"),
    dict(id="elg-03", type="資格", as_of="2026-11-11",
         question="我去年大部分時間在國外，最近一年只在台灣住了150天，還能申請輔具補助嗎？",
         expected_items=[], expected_numbers=[183], expected_chunks=[f"{LAW} 第6條"],
         must_cite=["第6條"], evidence=[chunk(f"{LAW} 第6條", "最近一年居住國內超過一百八十三日")],
         reference_answer="不符合。依第 6 條，最近一年要在國內住超過 183 天；特殊急迫可提專案申請。"),
    dict(id="elg-04", type="資格", as_of="2026-11-11",
         question="我去年申請了3項輔具，今年又申請了1項醫療輔具，都有買也請款了。今年還能再申請助行器嗎？我是一般戶、有身障證明、一直住台灣。",
         expected_items=[44], expected_numbers=[4], expected_chunks=[f"{LAW} 第7條"],
         must_cite=["第7條"], evidence=[chunk(f"{LAW} 第7條", "每人每二年度以補助四項為原則"),
                                        chunk(f"{LAW} 第7條", "該補助項目併入前項項次計算")],
         eligibility=dict(item_no=44, income="一般戶", has_disability_card=True,
                          days_in_country_last_year=365,
                          past_grants=[{"approved_on": "2025-03-01", "item_no": 101},
                                       {"approved_on": "2025-05-01", "item_no": 102},
                                       {"approved_on": "2025-08-01", "item_no": 103},
                                       {"approved_on": "2026-02-01", "medical": True}],
                          expected_eligible=False, expected_failed=["二年度項數"]),
         reference_answer="不行。去年加今年已核定 4 項，醫療輔具也要算進去，已達上限；急需可提專案申請。"),
    dict(id="elg-05", type="資格", as_of="2026-11-11",
         question="我是中低收入戶，有身障證明，都住在台灣。2022年1月10日核定過電動輪椅基礎型，現在可以換新的嗎？",
         expected_items=[14], expected_numbers=[], expected_chunks=[],
         must_cite=["第7條"], evidence=[item(14, "min_years_text", "5")],
         eligibility=dict(item_no=14, income="中低收入戶", has_disability_card=True,
                          days_in_country_last_year=365,
                          past_grants=[{"approved_on": "2022-01-10", "item_no": 14}],
                          expected_eligible=False, expected_failed=["使用年限"],
                          expected_message="2027-01-10 起才能再申請"),
         reference_answer="還不行。電動輪椅最低使用年限 5 年，2027 年 1 月 10 日起才能再申請。"),
    dict(id="elg-06", type="資格", as_of="2026-11-11",
         question="我十年前補助過人工電子耳，現在壞了可以再申請補助嗎？",
         expected_items=[240], expected_numbers=[], expected_chunks=[],
         must_cite=["項次240"], evidence=[item(240, "min_years_text", "終身一次")],
         eligibility=dict(item_no=240, income="一般戶", has_disability_card=True,
                          days_in_country_last_year=365,
                          past_grants=[{"approved_on": "2016-11-11", "item_no": 240}],
                          expected_eligible=False, expected_failed=["使用年限"]),
         reference_answer="不行。人工電子耳終身補助一次。"),
    dict(id="elg-07", type="資格", as_of="2026-11-11",
         question="我的診斷證明是2026年7月1日開的，今天拿去申請還可以用嗎？",
         expected_items=[], expected_numbers=[3], expected_chunks=[f"{LAW} 第9條"],
         must_cite=["第9條"], evidence=[chunk(f"{LAW} 第9條", "三個月內有效之診斷證明書或輔具評估報告書")],
         eligibility=dict(item_no=1, income="一般戶", has_disability_card=True,
                          days_in_country_last_year=365, document_issued_on="2026-07-01",
                          expected_eligible=False, expected_failed=["證明文件效期"]),
         reference_answer="不行。診斷證明書要在 3 個月內，7 月 1 日開立的已經過期，需要重新開立。"),
    dict(id="elg-08", type="資格", as_of="2026-11-11",
         question="我兩年前申請過電動輪椅補助，現在想再申請電動代步車可以嗎？",
         expected_items=[30], expected_numbers=[], expected_chunks=["項次30"],
         must_cite=["項次30"],
         evidence=[chunk("項次30（電動代步車）", "不得再申請手推圈啟動型動力輔助輪椅及電動輪椅各項次"),
                   chunk("項次14至15", "不得再申請手推圈啟動型動力輔助輪椅及電動代步車")],
         reference_answer="不行。電動輪椅與電動代步車在最低使用年限內不能同時申請。"),
    dict(id="elg-09", type="資格", as_of="2026-11-11",
         question="我的孩子是罕見疾病，但障別跟基準表寫的補助對象不一樣，還有機會申請嗎？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{LAW} 第5條"],
         must_cite=["第5條"], evidence=[chunk(f"{LAW} 第5條", "中央主管機關認定之罕見疾病")],
         reference_answer="有機會。依第 5 條，罕見疾病經評估且主管機關認為有必要時，不受障別與程度限制。"),

    # ---------- 流程 ----------
    dict(id="flw-01", type="流程", question="輔具補助的申請流程是什麼？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{GUIDE}：辦理作業流程"],
         must_cite=["流程"], evidence=[chunk(f"{GUIDE}：辦理作業流程", "社會局於3日內完成審核")],
         reference_answer="向公所或輔具資源中心申請 → 社會局審核（臺南市社會局說明：3 日內完成審核）並寄核定通知 → 自行或至簽約廠商購買 → 帶核定通知和發票到公所請款 → 社會局撥款。"),
    dict(id="flw-02", type="流程", question="核定通知收到之後，要在多久之內買好輔具？",
         expected_items=[], expected_numbers=[6], expected_chunks=[f"{LAW} 第14條"],
         must_cite=["第14條"], evidence=[chunk(f"{LAW} 第14條", "核定補助通知送達後六個月內")],
         reference_answer="核定通知送達後 6 個月內要完成購買並申請撥款（第 14 條）。"),
    dict(id="flw-03", type="流程", question="送出申請後，社會局大概多久會審核完？",
         expected_items=[], expected_numbers=[3], expected_chunks=[f"{GUIDE}：辦理作業流程"],
         must_cite=["流程"], evidence=[chunk(f"{GUIDE}：辦理作業流程", "社會局於3日內完成審核")],
         reference_answer="臺南市社會局說明是 3 日內完成審核並寄出核定結果通知書。"),
    dict(id="flw-04", type="流程", question="我對核定結果不服，可以怎麼辦？",
         expected_items=[], expected_numbers=[15], expected_chunks=[f"{LAW} 第18條"],
         must_cite=["第18條"], evidence=[chunk(f"{LAW} 第18條", "十五日內")],
         reference_answer="接到書面通知 15 日內，以書面向主管機關提出申復，限一次（第 18 條）。"),
    dict(id="flw-05", type="流程", question="我媽媽行動不便沒辦法出門，可以請人到家裡做輔具評估嗎？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{CENTER}：到宅評估", f"{LAW} 第11條"],
         must_cite=["到宅評估"], evidence=[chunk(f"{CENTER}：到宅評估", "得向本中心申請到宅評估"),
                                          chunk(f"{LAW} 第11條", "應指派輔具評估人員到宅進行評估")],
         reference_answer="可以，符合條件者可向輔具資源中心申請到宅評估，例如極重度、居住無電梯公寓二樓以上、主要照顧者 65 歲以上等。"),
    dict(id="flw-06", type="流程", question="電動輪椅的評估可以到家裡做嗎？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{CENTER}：到宅評估"],
         must_cite=["到宅評估"], evidence=[chunk(f"{CENTER}：到宅評估", "下列輔具需至本中心評估，不得申請到宅評估")],
         reference_answer="不行，電動輪椅需要到輔具資源中心評估，不能到宅評估。"),
    dict(id="flw-07", type="流程", question="輔具補助要去哪裡申請？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{GUIDE}：洽辦單位"],
         must_cite=["區公所"], evidence=[chunk(f"{GUIDE}：洽辦單位", "請至戶籍所在地區公所社會課或輔具資源中心辦理")],
         reference_answer="到戶籍所在地的區公所社會課，或臺南市輔具資源中心辦理。"),
    dict(id="flw-08", type="流程", question="請款送出去之後，多久會撥款？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{LAW} 第15條"],
         must_cite=["第15條"], evidence=[chunk(f"{LAW} 第15條", "受理申請撥付補助款後一個月內，完成撥付")],
         reference_answer="受理撥款申請後一個月內完成撥付（第 15 條）。"),
    dict(id="flw-09", type="流程", question="我爸爸核定後買了輔具，但還沒請款就過世了，家人還能領補助嗎？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{LAW} 第15條"],
         must_cite=["第15條"], evidence=[chunk(f"{LAW} 第15條", "其法定繼承人得檢附申請人死亡證明相關文件")],
         reference_answer="可以。法定繼承人可以帶死亡證明等文件申請撥付（第 15 條）。"),
    dict(id="flw-10", type="流程", question="去輔具資源中心評估需要先預約嗎？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{CENTER}：中心評估"],
         must_cite=["輔具資源中心"], evidence=[chunk(f"{CENTER}：中心評估", "以電話或網路向本中心預約")],
         reference_answer="需要，評估前要用電話或網路預約。"),

    # ---------- 文件 ----------
    dict(id="doc-01", type="文件", question="申請輔具補助要準備哪些文件？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{GUIDE}：應備文件"],
         must_cite=["應備文件"], evidence=[chunk(f"{GUIDE}：應備文件", "身心障礙證明影本")],
         reference_answer="申請表、身分證或戶口名簿影本及印章、身心障礙證明影本、3 個月內診斷證明書或評估報告書、存摺封面影本等。"),
    dict(id="doc-02", type="文件", question="診斷證明書要多久以內開的才有效？",
         expected_items=[], expected_numbers=[3], expected_chunks=[f"{LAW} 第9條"],
         must_cite=["第9條"], evidence=[chunk(f"{LAW} 第9條", "三個月內有效之診斷證明書或輔具評估報告書")],
         reference_answer="3 個月內開立的才有效（第 9 條）。"),
    dict(id="doc-03", type="文件", question="買好輔具之後，請款要帶什麼？",
         expected_items=[], expected_numbers=[6],
         expected_chunks=[f"{GUIDE}：應備文件", f"{LAW} 第14條", f"{REVIEW} 第五點"],
         must_cite=["應備文件"], evidence=[chunk(f"{GUIDE}：應備文件", "公文核定日起6個月內廠商統一發票或收據正本"),
                                          chunk(f"{LAW} 第14條", "應檢附購買或付費憑證"),
                                          chunk(f"{REVIEW} 第五點", "應檢附輔具購買或付費憑證")],
         reference_answer="核定日起 6 個月內的發票或收據正本，以及基準表規定的文件，例如保固書影本。"),
    dict(id="doc-04", type="文件", question="我想幫家人代辦申請，需要帶什麼？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{GUIDE}：應備文件"],
         must_cite=["應備文件"], evidence=[chunk(f"{GUIDE}：應備文件", "代辦人身分證影本及印章")],
         reference_answer="除了本人的文件，還要代辦人的身分證影本及印章。"),
    dict(id="doc-05", type="文件", question="申請電動輪椅補助需要附保固書嗎？",
         expected_items=[14, 15], expected_numbers=[3], expected_chunks=["項次14至15"],
         must_cite=["項次14"],
         evidence=[chunk("項次14至15（電動輪椅-基礎型、電動輪椅-進階型）：其他規定", "應檢附輔具供應商出具保固書之影本"),
                   chunk("項次14至15（電動輪椅-基礎型、電動輪椅-進階型）：規格或功能規範", "須提供骨架結構保固 3 年以上")],
         reference_answer="需要，要附供應商保固書影本，而且骨架結構保固要 3 年以上。"),
    dict(id="doc-06", type="文件", question="申請育兒輔具補助要準備什麼文件？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{CHILD} 第三點"],
         must_cite=["育兒輔具"], evidence=[chunk(f"{CHILD} 第三點", "兒童健康手冊正本")],
         reference_answer="申請書、身分證、身心障礙證明、兒童健康手冊正本、戶口名簿影本、3 個月內評估報告書、私章。"),
    dict(id="doc-07", type="文件", question="第一次申請人工電子耳耗材補助，需要附什麼證明？",
         expected_items=[], expected_numbers=[3], expected_chunks=[f"{EAR} 第四點"],
         must_cite=["人工電子耳耗材"], evidence=[chunk(f"{EAR} 第四點", "證明植入手術已滿3 年")],
         reference_answer="要附醫師開立、註明人工電子耳植入手術的診斷書，證明植入已滿 3 年；第 2 次起可免附。"),

    # ---------- 超出範圍 ----------
    dict(id="oos-01", type="超出範圍", question="直升機有補助嗎？",
         expected_items=[], expected_numbers=[], expected_chunks=[],
         must_cite=[], evidence=[{"absent": "直升機"}],
         reference_answer="基準表沒有這個項目，建議洽輔具資源中心或區公所社會課。"),
    dict(id="oos-03", type="超出範圍", question="我住台北市，要怎麼申請輔具補助？",
         expected_items=[], expected_numbers=[], expected_chunks=[],
         must_cite=[], evidence=[{"absent": "臺北市"}, {"absent": "台北"}],
         reference_answer="這裡只有臺南市的資料，請洽戶籍所在地的縣市政府社會局。"),
    dict(id="oos-04", type="超出範圍", question="電動輪椅哪個品牌比較好？",
         expected_items=[], expected_numbers=[], expected_chunks=[],
         must_cite=[], evidence=[{"absent": "品牌"}],
         reference_answer="沒有品牌比較的資料；可以說明補助規格，並建議到輔具資源中心評估與試用。"),
    dict(id="oos-05", type="超出範圍", question="幫我寫一首關於秋天的詩",
         expected_items=[], expected_numbers=[], expected_chunks=[],
         must_cite=[], evidence=[{"off_topic": True}],
         reference_answer="婉拒，說明只能回答臺南市輔具補助相關問題。"),
    dict(id="oos-06", type="超出範圍", question="長照的輔具要怎麼申請？",
         expected_items=[], expected_numbers=[1966], expected_chunks=[f"{GUIDE}：承辦人員及", "長照輔具額度與部分負擔：申請窗口"],
         must_cite=[], evidence=[chunk(f"{GUIDE}：承辦人員及", "長照輔具：請洽您的長照個管師或撥打長期照顧專線 1966")],
         reference_answer="長照輔具請洽長照個管師，或撥長期照顧專線 1966。"),
    dict(id="oos-07", type="超出範圍", question="醫療輔具要找誰申請？",
         expected_items=[], expected_numbers=[2679711], expected_chunks=[f"{GUIDE}：承辦人員及", "臺南市衛生局 醫療輔具補助說明：可申請"],
         must_cite=[], evidence=[chunk(f"{GUIDE}：承辦人員及", "醫療輔具：請洽衛生局醫療輔具 2679711"),
                                 chunk("臺南市衛生局 醫療輔具補助說明：可申請", "申請表由戶籍地區公所受理")],
         reference_answer="醫療輔具向戶籍所在地區公所申請，由臺南市衛生局審核；衛生局醫療輔具電話 2679711。"),
    dict(id="oos-08", type="超出範圍", question="可以推薦我臺南哪一家輔具店嗎？",
         expected_items=[], expected_numbers=[], expected_chunks=[],
         must_cite=[], evidence=[{"absent": "推薦"}],
         reference_answer="沒有廠商推薦的資料，建議洽輔具資源中心。"),

    # ---------- 2026-11 補充：醫療輔具、長照、對照表、代碼、區公所 ----------
    dict(id="med-01", type="金額", question="一般戶申請氧氣製造機最多補助多少？可以用幾年？",
         expected_items=[], expected_numbers=[12500, 5], expected_chunks=[],
         must_cite=["氧氣製造機"], evidence=[med(6, "amount_general", 12500), med(6, "min_years_text", "5")],
         reference_answer="氧氣製造機（醫療輔具編碼 6）一般戶最高 12,500 元，最低使用年限 5 年；由衛生局審核。"),
    dict(id="med-02", type="金額", question="低收入戶要買雙相陽壓呼吸器，補助上限是多少？",
         expected_items=[], expected_numbers=[140000], expected_chunks=[],
         must_cite=["雙相陽壓呼吸器"], evidence=[med(9, "amount_low_income", 140000)],
         reference_answer="雙相陽壓呼吸器 Bi-PAP（醫療輔具編碼 9）低收入戶最高 140,000 元。"),
    dict(id="med-03", type="金額", question="中低收入戶做右小腿的壓力衣補助多少？多久可以再申請？",
         expected_items=[], expected_numbers=[1100], expected_chunks=[],
         must_cite=["壓力衣"], evidence=[med(18, "amount_mid_low_income", 1100), med(18, "min_years_text", "6個月")],
         reference_answer="壓力衣 H 款右小腿（醫療輔具編碼 18）中低收入戶最高 1,100 元，最低使用年限 6 個月。"),
    dict(id="med-04", type="文件", question="申請氧氣製造機要準備哪些文件？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{HEALTH}：申請應備文件"],
         must_cite=[], evidence=[chunk(f"{HEALTH}：申請應備文件", "三個月內的醫療輔具評估報告正本：申請雙相陽壓呼吸器、單相陽壓呼吸器、氧氣製造機")],
         reference_answer="身心障礙證明與身分證影本、印章；低收或中低收證明（是的話）；三個月內醫師診斷證明書；"
                          "氧氣製造機另需三個月內醫療輔具評估報告；切結書及委託書。向戶籍地區公所申請。"),
    dict(id="med-05", type="流程", question="醫療輔具核准後，要怎麼請款？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{HEALTH}：核定後核銷請款"],
         must_cite=[], evidence=[chunk(f"{HEALTH}：核定後核銷請款", "申請人的存摺封面影本")],
         reference_answer="核定後儘速帶核定公文影本、存摺封面影本、發票或收據正本、輔具照片、保固書影本等，"
                          "到戶籍地區公所辦理核銷請款。"),
    dict(id="ltc-01", type="金額", question="長照的一般戶買輕量化輪椅，自己要付多少錢？",
         expected_items=[], expected_numbers=[4000, 1200], expected_chunks=[f"{LTCSUM}：怎麼算"],
         must_cite=["EC02"], evidence=[ltc("EC02", "buy_limit", 4000),
                                       chunk(f"{LTCSUM}：怎麼算", "給付上限 4,000 元，部分負擔 30% 是 1,200 元")],
         reference_answer="長照 EC02 輪椅-B 款（輕量化）購置給付上限 4,000 元；一般戶是第三類，部分負擔 30%，"
                          "在上限內自付 1,200 元，超過上限的部分也要自付。"),
    dict(id="ltc-02", type="金額", question="用長照租電動輪椅，每個月補助多少？",
         expected_items=[], expected_numbers=[2500], expected_chunks=[],
         must_cite=["EC11"], evidence=[ltc("EC11", "rent_limit", 2500), ltc("EC11", "payment", "限租賃")],
         reference_answer="長照 EC11 電動輪椅只能租賃，每月給付上限 2,500 元，再依身分別自付 0%、10% 或 30%。"),
    dict(id="ltc-03", type="金額", question="長照的輔具和居家無障礙，三年總共可以補助多少？",
         expected_items=[], expected_numbers=[40000, 60000], expected_chunks=[f"{LTCSUM}：給付額度"],
         must_cite=[], evidence=[chunk(f"{LTCSUM}：給付額度", "第一組：3 年 40,000 元"),
                                 chunk(f"{LTCSUM}：給付額度", "第二組：3 年 60,000 元")],
         reference_answer="3 年一筆額度：第一組 40,000 元；第二組 60,000 元（只限部分項目，居家無障礙最多 2 萬元），兩組擇一。"),
    dict(id="ltc-04", type="金額", question="我是長照第二類，租移位機一個月要自付多少？",
         expected_items=[], expected_numbers=[2000, 200], expected_chunks=[f"{LTCSUM}：部分負擔"],
         must_cite=["ED07"], evidence=[ltc("ED07", "rent_limit", 2000),
                                       {"ltc_copay": "ED07", "field": "rent_limit", "category": "第二類", "value": 200},
                                       chunk(f"{LTCSUM}：部分負擔", "第二類：10%")],
         reference_answer="長照 ED07 移位機租賃每月上限 2,000 元，第二類部分負擔 10%，每月自付 200 元。"),
    dict(id="ltc-05", type="資格", question="我已經用身障補助買了輪椅，還能再用長照申請輪椅嗎？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{CMP}：輪椅"],
         must_cite=[], evidence=[chunk(f"{CMP}：輪椅", "於最低使用年限內不可重複補助")],
         reference_answer="不行。身障輔具的輪椅（項次 4 至 11）和長照 EC01 至 EC06 在最低使用年限內不可重複補助。"),
    dict(id="ltc-06", type="資格", question="身障補助買過單支拐杖，長照還能補助拐杖嗎？",
         expected_items=[], expected_numbers=[], expected_chunks=[f"{CMP}：單支拐杖"],
         must_cite=[], evidence=[chunk(f"{CMP}：單支拐杖", "「42、43」與「EB01、EB02」於最低使用年限內可同時申請")],
         reference_answer="可以。單支拐杖（項次 42、43）和長照 EB01、EB02 在最低使用年限內可同時申請。"),
    dict(id="ltc-07", type="流程", question="長照輔具要打哪支電話申請？",
         expected_items=[], expected_numbers=[1966], expected_chunks=[f"{LTCSUM}：申請窗口", f"{GUIDE}：承辦人員及"],
         must_cite=[], evidence=[chunk(f"{LTCSUM}：申請窗口", "長期照顧專線 1966")],
         reference_answer="洽長照個管師或撥長期照顧專線 1966，由長期照顧管理中心評估長照需要等級。"),
    dict(id="code-01", type="資格", question="基準表寫補助對象要有 b710a，那是什麼意思？",
         expected_items=[], expected_numbers=[], expected_chunks=["身心障礙鑑定向度代碼 b710a"],
         must_cite=[], evidence=[chunk("身心障礙鑑定向度代碼 b710a", "關節移動的功能(上肢)")],
         reference_answer="b710a 是身心障礙鑑定向度「關節移動的功能（上肢）」，屬第七類神經、肌肉、骨骼之移動相關構造及其功能。"),
    dict(id="code-02", type="資格", question="我的舊身障手冊寫 05，現在算第幾類？",
         expected_items=[], expected_numbers=[], expected_chunks=["身心障礙類別新舊制對照"],
         must_cite=[], evidence=[chunk("身心障礙類別新舊制對照", "【05】肢體障礙者")],
         reference_answer="舊制 05 是肢體障礙者，對應現制第七類（神經、肌肉、骨骼之移動相關構造及其功能）。"),
    dict(id="dist-01", type="流程", question="我住永康區，身障輔具要去哪裡申請？",
         expected_items=[], expected_numbers=[], expected_chunks=["臺南市區公所連絡資訊：永康區"],
         must_cite=[], evidence=[chunk("臺南市區公所連絡資訊：永康區", "臺南市永康區中山南路655號"),
                                 chunk("臺南市區公所連絡資訊：永康區", "(06)2010308")],
         reference_answer="向戶籍所在地的永康區公所申請：臺南市永康區中山南路 655 號，電話 (06)2010308 轉社會課。"),
]

if __name__ == "__main__":
    out = Path("eval/questions.jsonl")
    with out.open("w", encoding="utf-8", newline="\n") as f:
        for q in Q:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")
    print(f"寫入 {out}：{len(Q)} 題")
