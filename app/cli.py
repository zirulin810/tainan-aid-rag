"""指令列問答：uv run python -m app.cli

對話紀錄只存在這個程式的記憶體裡，結束就消失。
"""

import os
import sys

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")  # 關掉 Pydantic AI 啟動時的廣告橫幅

from app.config import load_dotenv
from app import usage
from app.agent import Deps, ask
from app.db import connect
from app.suggestions import split_suggestions


def main() -> None:
    load_dotenv()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("請先在 .env 設定 ANTHROPIC_API_KEY（到 https://console.anthropic.com 建立）")
    history = []
    with connect() as conn:
        deps = Deps(conn=conn)
        used, cost = usage.get_usage(conn)
        print(f"台南輔具補助問答（輸入空白行結束）｜本月已用 {used}/{usage.monthly_limit()} 題，"
              f"約 ${cost:.2f}")
        while True:
            try:
                question = input("\n你：").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not question:
                break
            answer, history = ask(deps, question, history)
            body, suggestions = split_suggestions(answer)
            print(f"\n助理：{body}")
            if suggestions:
                print("\n你可以接著問：" + "／".join(suggestions))


if __name__ == "__main__":
    main()
