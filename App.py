
import os
import json
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get("PORT", 10000))
API_KEY = os.environ.get("GEMINI_API_KEY", "")
MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
ROOT = Path(__file__).parent


def ask_gemini(prompt):
    if not API_KEY:
        raise ValueError("کلید هوش مصنوعی در Render تنظیم نشده است.")

    url = (
        "https://generativelanguage.googleapis.com/v1beta/"
        f"models/{MODEL}:generateContent?key={API_KEY}"
    )

    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.5,
            "maxOutputTokens": 4096
        }
    }

    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise ValueError(
            "خطای سرویس هوش مصنوعی: " +
            error.read().decode("utf-8", errors="replace")[:500]
        )

    return data["candidates"][0]["content"]["parts"][0]["text"]


def parse_json(text):
    text = text.strip()

    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]

    start = text.find("{")
    end = text.rfind("}")

    if start < 0 or end < start:
        raise ValueError("خروجی آزمون معتبر نیست.")

    return json.loads(text[start:end + 1])


class Server(BaseHTTPRequestHandler):

    def send_json(self, status, data):
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        path = self.path.split("?")[0]

        if path in ("/", "/index.html"):
            file = ROOT / "index.html"

            if not file.exists():
                return self.send_json(404, {"error": "index.html پیدا نشد"})

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(file.read_bytes())
            return

        if path == "/health":
            return self.send_json(200, {
                "status": "online",
                "ai_configured": bool(API_KEY)
            })

        self.send_json(404, {"error": "صفحه پیدا نشد"})

    def do_POST(self):
        if self.path != "/api/ai":
            return self.send_json(404, {"error": "مسیر نامعتبر"})

        try:
            length = int(self.headers.get("Content-Length", 0))

            if length > 100000:
                return self.send_json(413, {"error": "درخواست بیش از حد بزرگ است."})

            data = json.loads(self.rfile.read(length).decode("utf-8"))
            mode = data.get("mode")

            if mode == "chat":
                prompt = f"""
تو NOVA AI هستی؛ یک دستیار هوشمند فارسی.
واضح، دقیق و مرحله‌به‌مرحله پاسخ بده.
اگر اطلاعات کافی نداری، صادقانه بگو.
پایه: {data.get('grade', 'عمومی')}
درس: {data.get('subject', 'عمومی')}
سؤال:
{str(data.get('question', ''))[:12000]}
"""
                answer = ask_gemini(prompt)
                return self.send_json(200, {"answer": answer})

            if mode == "summary":
                text = data.get("text", "")

                if not text.strip():
                    return self.send_json(400, {"error": "متن خالی است."})

                prompt = f"""
متن زیر را به فارسی خلاصه کن.
نکته‌های مهم و واژه‌های کلیدی را مشخص کن.
چیزی خارج از متن اختراع نکن.

{text[:20000]}
"""
                return self.send_json(200, {
                    "answer": ask_gemini(prompt)
                })

            if mode == "quiz":
                count = max(3, min(20, int(data.get("count", 10))))

                prompt = f"""
فقط JSON معتبر تولید کن، بدون توضیح اضافی.

ساختار:
{{
 "questions": [
  {{
   "question": "متن سؤال",
   "options": ["الف", "ب", "ج", "د"],
   "answer_index": 0,
   "explanation": "توضیح پاسخ"
  }}
 ]
}}

دقیقاً چهار گزینه برای هر سؤال.
answer_index عددی بین صفر تا سه باشد.
سؤال‌ها تازه و آموزشی باشند.
از کپی‌کردن آزمون‌های سایت‌ها خودداری کن.

پایه: {data.get('grade')}
درس: {data.get('subject')}
مبحث: {data.get('topic')}
تعداد: {count}
"""

                result = parse_json(ask_gemini(prompt))
                questions = result.get("questions", [])

                questions = [
                    q for q in questions
                    if isinstance(q.get("question"), str)
                    and isinstance(q.get("options"), list)
                    and len(q["options"]) == 4
                    and q.get("answer_index") in (0, 1, 2, 3)
                ]

                return self.send_json(200, {
                    "questions": questions[:count]
                })

            return self.send_json(400, {
                "error": "نوع درخواست ناشناخته است."
            })

        except Exception as error:
            return self.send_json(500, {
                "error": str(error)
            })


if __name__ == "__main__":
    print("NOVA AI is running on port", PORT)
    ThreadingHTTPServer(("0.0.0.0", PORT), Server).serve_forever()

