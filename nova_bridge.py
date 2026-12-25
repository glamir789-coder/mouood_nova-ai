from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse
from pathlib import Path
import json
import threading
import time

HOST = "127.0.0.1"
PORT = 8787

DATA_FILE = Path("nova_messages.json")
messages = []
lock = threading.Lock()

def save_message(text, sender="ناشناس", chat="گروه"):
    item = {
        "text": str(text),
        "sender": str(sender),
        "chat": str(chat),
        "time": time.strftime("%H:%M:%S")
    }

    with lock:
        messages.append(item)
        del messages[:-300]

        DATA_FILE.write_text(
            json.dumps(messages, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

class Handler(BaseHTTPRequestHandler):
    def send_json(self, data):
        raw = json.dumps(
            data, ensure_ascii=False
        ).encode("utf-8")

        self.send_response(200)
        self.send_header(
            "Content-Type",
            "application/json; charset=utf-8"
        )
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "null")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/messages":
            with lock:
                self.send_json(messages)
        else:
            self.send_error(404)

    def log_message(self, *args):
        pass

def start_server():
    server = HTTPServer((HOST, PORT), Handler)
    print("NOVA bridge:", PORT)
    server.serve_forever()

if __name__ == "__main__":
    start_server()
  
