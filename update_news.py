import os
import re
import json
import datetime
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import feedparser
from groq import Groq

GROQ_API_KEY = os.environ["GROQ_API_KEY"]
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

SKIP_KEYWORDS = (
    "whisper",
    "orpheus",
    "tts",
    "guard",
    "safeguard",
    "vision",
    "embed",
    "playai",
    "distil",
)


def fetch_articles():
    items = []
    for url in RSS_URLS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:6]:
                title = entry.get("title", "").strip()
                summary = re.sub(r"<[^>]+>", "", entry.get("summary", "")).strip()
                link = entry.get("link", "").strip()
                if title:
                    items.append({
                        "title": title,
                        "summary": summary[:180],
                        "link": link,
                    })
        except Exception as e:
            print(f"RSS 수집 스킵 ({url}): {e}")
    return items


def format_articles_text(items):
    lines = []
    for idx, item in enumerate(items[:24], 1):
        lines.append(
            f"{idx}. 제목: {item['title']} | "
            f"요약: {item['summary']} | "
            f"링크: {item['link']}"
        )
    return "\n".join(lines)


def get_text_models(client):
    models = []
    try:
        for m in client.models.list().data:
            mid = getattr(m, "id", "") or ""
            low = mid.lower()
            if mid and not any(k in low for k in SKIP_KEYWORDS):
                models.append(mid)
    except Exception as e:
        print(f"모델 목록 조회 실패: {e}")

    defaults = [
        "llama-3.1-8b-instant",
        "llama-3.3-70b-versatile",
        "gemma2-9b-it",
    ]
    for d in defaults:
        if d not in models:
            models.append(d)
    return models


def extract_json_object(text):
    if not text:
        return None
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except Exception:
        pass
    match = re.search(r"\{[\s\S]*\}", cleaned)
    if match:
        try:
            return json.loads(match.group(0))
        except Exception:
            return None
    return None


def build_fallback_briefing(raw_items):
    picked = raw_items[:4] if raw_items else []
    while len(picked) < 4:
        picked.append({
            "title": "주요 경제 뉴스 점검",
            "summary": "오늘 주요 경제 지표를 확인해 보세요.",
            "link": SITE_URL,
        })

    categories = ["거시경제", "거시경제", "투자/산업", "투자/산업"]
    brief_items = []
    for i, art in enumerate(picked):
        brief_items.append({
            "category": categories[i],
            "title": art["title"],
            "summary": art["summary"] or art["title"],
            "term_title": "시장 변동성",
            "term_desc": "자산 가격이나 금리·환율이 짧은 기간에 오르내리는 정도를 뜻해요. 파도가 높을수록 배의 흔들림이 커지는 것처럼 시장도 큰 폭으로 움직일 수 있어요.",
            "invest_point": "단기 등락에 일희일비하기보다 분할 매수와 본인의 투자 목표를 먼저 점검해 보세요.",
            "source_url": art["link"] or SITE_URL,
        })

    return {
        "headline": picked[0]["title"],
        "items": brief_items,
    }


def generate_briefing(raw_items):
    if not raw_items:
        return build_fallback_briefing(raw_items)

    client = Groq(api_key=GROQ_API_KEY)
    models = get_text_models(client)
    news_text = format_articles_text(raw_items)

    prompt = (
        "너는 대학생에게 매일 아침 시사경제와 투자 기초를 알려주는 멘토야. "
        "아래 기사 목록에서 핵심 이슈 4가지를 골라(거시경제 2개, 투자/산업 2개) "
        "순수 JSON 형식으로만 답해줘.\n\n"
        "[기사 목록]\n"
        f"{news_text}\n\n"
        "[출력 JSON 형식]\n"
        "{\n"
        '  "headline": "오늘 경제를 관통하는 한 줄 요약",\n'
        '  "items": [\n'
        "    {\n"
        '      "category": "거시경제",\n'
        '      "title": "이슈 제목",\n'
        '      "summary": "3문장 이내 요약",\n'
        '      "term_title": "핵심 경제/투자 용어 1개",\n'
        '      "term_desc": "대학생 눈높이 쉬운 설명과 비유 (2~3문장)",\n'
        '      "invest_point": "시장 영향과 투자 체크포인트 (2문장)",\n'
        '      "source_url": "원문 기사 링크"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    for model_name in models:
        try:
            resp = client.chat.completions.create(
                model=model_name,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
            )
            content = resp.choices[0].message.content or ""
            parsed = extract_json_object(content)
            if isinstance(parsed, dict) and parsed.get("headline") and isinstance(parsed.get("items"), list) and len(parsed["items"]) > 0:
                print(f"브리핑 생성 성공 모델: {model_name}")
                return parsed
        except Exception as e:
            print(f"모델 시도 실패 ({model_name}): {e}")
            continue

    print("모든 AI 모델 호출 실패 -> 기본 요약으로 대체합니다.")
    return build_fallback_briefing(raw_items)


def save_data(briefing_data):
    kst = datetime.timezone(datetime.timedelta(hours=9))
    today_str = datetime.datetime.now(kst).strftime("%Y-%m-%d")
    headline = str(briefing_data.get("headline", "오늘의 경제 브리핑")).strip()
    items = briefing_data.get("items", [])

    data_file = "data.json"
    if os.path.exists(data_file):
        with open(data_file, "r", encoding="utf-8") as f:
            history = json.load(f)
    else:
        history = []

    history = [d for d in history if d.get("date") != today_str]
    history.insert(0, {
        "date": today_str,
        "headline": headline,
        "items": items,
    })
    history = history[:30]

    with open(data_file, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

    return today_str, headline, items


def send_email(today_str, headline, items):
    subject = f"[{today_str}] 아침 경제 브리핑: {headline[:40]}"

    blocks = []
    for it in items:
        blocks.append(
            f"[{it.get('category', '경제')}] {it.get('title', '')}\n"
            f"- 요약: {it.get('summary', '')}\n"
            f"- 용어({it.get('term_title', '')}): {it.get('term_desc', '')}\n"
            f"- 투자 포인트: {it.get('invest_point', '')}\n"
            f"- 링크: {it.get('source_url', SITE_URL)}"
        )

    body = (
        f"[{today_str}] 오늘의 경제 브리핑이 도착했습니다.\n\n"
        f"오늘의 핵심: {headline}\n\n"
        f"웹사이트에서 보기: {SITE_URL}\n\n"
        "--- 요약 미리보기 ---\n\n" + "\n\n".join(blocks)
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
    raw_items = fetch_articles()
    briefing = generate_briefing(raw_items)
    today_str, headline, items = save_data(briefing)
    send_email(today_str, headline, items)
    print("업데이트 및 이메일 발송 완료!")
