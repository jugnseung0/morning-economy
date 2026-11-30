 import os
import json
import time
import datetime
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import feedparser
from google import genai
from google.genai import types
from google.genai import errors

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
EMAIL_SENDER = os.environ["EMAIL_SENDER"]
EMAIL_APP_PASSWORD = os.environ["EMAIL_APP_PASSWORD"]
EMAIL_RECEIVER = os.environ["EMAIL_RECEIVER"]
SITE_URL = os.environ.get("SITE_URL", "https://jugnseung0.github.io/morning-economy/")

RSS_URLS = [
    "https://www.hankyung.com/feed/economy",
    "https://www.hankyung.com/feed/finance",
    "https://www.mk.co.kr/rss/30100041/",
    "https://www.mk.co.kr/rss/50200011/",
]

def fetch_articles():
    articles = []
    for url in RSS_URLS:
        feed = feedparser.parse(url)
        for entry in feed.entries[:8]:
            title = entry.get("title", "").strip()
            summary = entry.get("summary", "").strip()
            link = entry.get("link", "").strip()
            if title:
                articles.append(f"- 제목: {title}\n  내용요약: {summary[:200]}\n  링크: {link}")
    return "\n".join(articles)

def get_available_flash_models(client):
    models = ["gemini-3.8-flash"]
    try:
        for m in client.models.list():
            name = m.name.replace("models/", "")
            if "flash" in name and name not in models:
                models.append(name)
    except Exception:
        pass
    return models

def generate_briefing(raw_news):
    client = genai.Client(api_key=GEMINI_API_KEY)
    models_to_try = get_available_flash_models(client)

    prompt = f"""
너는 경제를 이제 막 배우기 시작한 대학생에게 매일 아침 시사경제와 투자 기초를 알려주는 친절하고 유능한 멘토야.
아래 수집된 오늘의 최신 경제 기사 목록을 보고, 대학생이 반드시 알아야 할 핵심 이슈 4가지를 선별해 정리해 줘.
(거시경제/금리/환율 분야 2개 + 주식/ETF/산업 리포트 분야 2개 비율로 균형 있게 고를 것)

[수집된 기사 목록]
{raw_news}

반드시 아래 JSON 형식으로만 응답해 줘. (마크다운 코드블록 없이 순수 JSON만 출력)
{{
  "headline": "오늘 경제를 관통하는 한 줄 핵심 요약",
  "items": [
    {{
      "category": "거시경제" 또는 "투자/산업",
      "title": "이슈 제목 (이해하기 쉽게 다듬은 제목)",
      "summary": "무슨 일이 일어났는지 3문장 이내의 명확한 요약",
      "term_title": "이 기사에서 꼭 알아야 할 핵심 경제/투자 용어 1개",
      "term_desc": "대학생 눈높이에 맞춘 쉬운 용어 설명과 비유 (2~3문장)",
      "invest_point": "이 이슈가 주식/ETF/시장에 미치는 영향과 투자 체크포인트 (2문장)",
      "source_url": "원문 기사 링크"
    }}
  ]
}}
"""
    last_err = None
    for model_name in models_to_try:
        for attempt in range(5):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.4,
                    ),
                )
                return json.loads(response.text)
            except errors.ServerError as e:
                last_err = e
                time.sleep(10 * (attempt + 1))
            except errors.ClientError as e:
                last_err = e
                break
    raise last_err

def save_data(briefing_data):
    kst = datetime.timezone(datetime.timedelta(hours=9))
    today_str = datetime.datetime.now(kst).strftime("%Y-%m-%d")

    data_file = "data.json"
    if os.path.exists(data_file):
        with open(data_file, "r", encoding="utf-8") as f:
            history = json.load(f)
    else:
        history = []

    history = [d for d in history if d["date"] != today_str]
    history.insert(0, {
        "date": today_str,
        "headline": briefing_data["headline"],
        "items": briefing_data["items"]
    })
    history = history[:30]

    with open(data_file, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

    return today_str, briefing_data["headline"]

def send_email(today_str, headline, items):
    subject = f"☀️ [{today_str}] 아침 경제 브리핑: {headline[:40]}"

    items_text = "\n\n".join([
        f"[{i['category']}] {i['title']}\n"
        f"- 요약: {i['summary']}\n"
        f"- 용어({i['term_title']}): {i['term_desc']}\n"
        f"- 투자 포인트: {i['invest_point']}"
        for i in items
    ])

    body = (
        f"[{today_str}] 오늘의 경제 브리핑이 도착했습니다.\n\n"
        f"💡 오늘의 핵심:\n{headline}\n\n"
        f"👉 웹사이트에서 보기: {SITE_URL}\n\n"
        f"--- 요약 미리보기 ---\n\n{items_text}"
    )

    msg = MIMEMultipart()
    msg["From"] = EMAIL_SENDER
    msg["To"] = EMAIL_RECEIVER
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(EMAIL_SENDER, EMAIL_APP_PASSWORD)
        server.send_message(msg)

if __name__ == "__main__":
    raw_news = fetch_articles()
    briefing = generate_briefing(raw_news)
    today_str, headline = save_data(briefing)
    send_email(today_str, headline, briefing["items"])
    print("업데이트 및 이메일 발송 완료!")
