
import os
import json
import urllib.request
import urllib.error

from flask import Flask, request, jsonify, send_from_directory

app = Flask(__name__, static_folder="static")

API_KEY = os.environ.get("sk-ac7e70c00f0346f6b6a0faebc9dd0fd0", "")
API_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-chat"


@app.route("/")
def home():
    return send_from_directory("static", "index.html")


@app.route("/api/chat", methods=["POST"])
def chat():
    if not API_KEY:
        return jsonify({"error": "کلید DeepSeek در سرور تنظیم نشده است."}), 503

    data = request.get_json(silent=True) or {}
    message = str(data.get("message", "")).strip()

    if not message or len(message) > 5000:
        return jsonify({"error": "پیام خالی یا بیش از حد طولانی است."}), 400

    payload = {
        "model": MODEL,
        "messages": [
            {
                "role": "system",
                "content": "تو NOVA AI، دستیار آموزشی فارسی هستی. پاسخ‌ها دقیق، روشن و دوستانه باشند."
            },
            {
                "role": "user",
                "content": message
            }
        ],
        "stream": False
    }

    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {API_KEY}"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            result = json.loads(response.read().decode("utf-8"))

        answer = result["choices"][0]["message"]["content"]
        return jsonify({"answer": answer})

    except urllib.error.HTTPError as error:
        return jsonify({"error": f"خطای DeepSeek: {error.code}"}), 502
    except Exception:
        return jsonify({"error": "ارتباط با هوش مصنوعی برقرار نشد."}), 502


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
