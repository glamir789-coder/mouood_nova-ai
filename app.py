import os, json, re, urllib.request, urllib.error, urllib.parse
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get('PORT', '10000'))
API_KEY = os.environ.get('GEMINI_API_KEY', '').strip()
MODEL = os.environ.get('GEMINI_MODEL', 'gemini-2.0-flash')
ROOT = Path(__file__).resolve().parent
MAX_BODY = 120000


def gemini(prompt, temperature=0.35, max_tokens=5000):
    if not API_KEY:
        raise ValueError('کلید GEMINI_API_KEY در تنظیمات Environment سرویس Render تنظیم نشده است.')
    url = f'https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent?key={urllib.parse.quote(API_KEY)}'
    payload = {'contents': [{'parts': [{'text': prompt}]}], 'generationConfig': {'temperature': temperature, 'maxOutputTokens': max_tokens}}
    req = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode(), headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=90) as res:
            data = json.loads(res.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        detail = e.read().decode('utf-8', 'replace')[:700]
        raise ValueError(f'خطای Gemini ({e.code}): {detail}')
    except urllib.error.URLError as e:
        raise ValueError(f'ارتباط با سرویس هوش مصنوعی برقرار نشد: {e.reason}')
    try:
        return ''.join(p.get('text', '') for p in data['candidates'][0]['content']['parts'])
    except (KeyError, IndexError, TypeError):
        raise ValueError('سرویس هوش مصنوعی پاسخ متنی معتبری برنگرداند.')


class SearchParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.items=[]; self._title=False; self._snippet=False; self._url=''; self._t=''; self._s=''
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag == 'a' and ('result__a' in a.get('class','')):
            self._title=True; self._url=a.get('href',''); self._t=''
        if tag in ('a','div') and ('result__snippet' in a.get('class','')):
            self._snippet=True; self._s=''
    def handle_data(self, data):
        if self._title: self._t += data
        if self._snippet: self._s += data
    def handle_endtag(self, tag):
        if tag=='a' and self._title:
            if self._t.strip() and self._url.startswith('http'): self.items.append({'title':self._t.strip(),'url':self._url,'snippet':''})
            self._title=False
        if tag in ('a','div') and self._snippet:
            if self._s.strip() and self.items and not self.items[-1]['snippet']: self.items[-1]['snippet']=self._s.strip()
            self._snippet=False


def web_search(query, limit=8):
    # Search public web results only. This does not bypass login, paywalls, or site restrictions.
    q = urllib.parse.urlencode({'q': query})
    req = urllib.request.Request('https://html.duckduckgo.com/html/?' + q, headers={'User-Agent':'Mozilla/5.0 (compatible; NOVAAI/1.0)'})
    try:
        with urllib.request.urlopen(req, timeout=18) as res: html = res.read(1_500_000).decode('utf-8','replace')
    except Exception as e:
        raise ValueError('جست‌وجوی وب فعلاً در دسترس نیست؛ کمی بعد دوباره امتحان کن.')
    parser=SearchParser(); parser.feed(html)
    unique=[]; seen=set()
    for x in parser.items:
        if x['url'] not in seen:
            seen.add(x['url']); unique.append(x)
        if len(unique)>=limit: break
    return unique


def parse_json(text):
    text=text.strip()
    text=re.sub(r'^```(?:json)?\s*|\s*```$', '', text, flags=re.I)
    a=text.find('{'); b=text.rfind('}')
    if a<0 or b<a: raise ValueError('ساختار خروجی آزمون معتبر نیست.')
    return json.loads(text[a:b+1])

class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, obj):
        raw=json.dumps(obj,ensure_ascii=False).encode('utf-8')
        self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Content-Length',str(len(raw))); self.send_header('Cache-Control','no-store'); self.send_header('Access-Control-Allow-Origin','*'); self.end_headers(); self.wfile.write(raw)
    def do_OPTIONS(self):
        self.send_response(204); self.send_header('Access-Control-Allow-Origin','*'); self.send_header('Access-Control-Allow-Headers','Content-Type'); self.send_header('Access-Control-Allow-Methods','GET,POST,OPTIONS'); self.end_headers()
    def do_GET(self):
        path=self.path.split('?',1)[0]
        if path in ('/','/index.html'):
            f=ROOT/'index.html'
            if not f.exists(): return self.send_json(404,{'error':'index.html پیدا نشد'})
            raw=f.read_bytes(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw); return
        if path=='/health': return self.send_json(200,{'status':'online','ai_configured':bool(API_KEY),'model':MODEL})
        return self.send_json(404,{'error':'مسیر پیدا نشد'})
    def do_POST(self):
        if self.path not in ('/api/ai','/api/search'): return self.send_json(404,{'error':'مسیر نامعتبر است'})
        try:
            length=int(self.headers.get('Content-Length','0'))
            if length<=0 or length>MAX_BODY: return self.send_json(413,{'error':'اندازه درخواست نامعتبر است.'})
            data=json.loads(self.rfile.read(length).decode('utf-8')); mode=data.get('mode','')
            if self.path=='/api/search':
                query=str(data.get('query','')).strip()
                if len(query)<2: return self.send_json(400,{'error':'عبارت جست‌وجو کوتاه است.'})
                return self.send_json(200,{'results':web_search(query,8)})
            if mode=='chat':
                question=str(data.get('question','')).strip()
                if not question: return self.send_json(400,{'error':'سؤال خالی است.'})
                prompt=f'''تو NOVA AI، دستیار آموزشی فارسی هستی. پاسخ روشن، دقیق، مناسب دانش‌آموز و مرحله‌به‌مرحله بده. اگر مطمئن نیستی صریح بگو و اطلاعات نساز. پایه: {data.get('grade','عمومی')}\nپرسش: {question[:12000]}'''
                return self.send_json(200,{'answer':gemini(prompt)})
            if mode=='summary':
                text=str(data.get('text','')).strip()
                if not text: return self.send_json(400,{'error':'متن درس خالی است.'})
                if len(text)>50000: return self.send_json(413,{'error':'متن خیلی طولانی است؛ آن را به چند بخش تقسیم کن.'})
                prompt=f'''متن زیر را به فارسی و فقط بر اساس محتوای خودش خلاصه کن. سطح: {data.get('level','کامل')}. هیچ نکته یا واقعیتی از خودت اضافه نکن. ساختار: عنوان، خلاصه مفهومی، تیترهای اصلی، تعریف‌ها، نکات مهم، فرمول‌ها/تاریخ‌ها در صورت وجود، مثال‌های موجود در متن، پرسش‌های مرور. اگر بخشی در متن وجود ندارد، آن را حذف کن. پایه: {data.get('grade','عمومی')}\n\nمتن:\n{text}'''
                return self.send_json(200,{'answer':gemini(prompt,0.2,6500)})
            if mode=='quiz':
                grade=str(data.get('grade','')).strip(); subject=str(data.get('subject','')).strip(); topic=str(data.get('topic','')).strip(); count=max(3,min(20,int(data.get('count',5))))
                if not subject or not topic: return self.send_json(400,{'error':'پایه، درس و مبحث را کامل کن.'})
                query=f'نمونه سوال {subject} {grade} {topic} سایت گاما همیار'
                sources=web_search(query,7)
                if not sources: return self.send_json(200,{'questions':[],'sources':[],'notice':'نتیجه عمومی قابل‌استفاده‌ای پیدا نشد. عبارت درس یا فصل را دقیق‌تر کن.'})
                source_text='\n'.join(f"عنوان: {x['title']}\nنشانی: {x['url']}\nخلاصه نتیجه: {x['snippet']}" for x in sources)
                prompt=f'''فقط JSON معتبر تولید کن. از اطلاعات منبع‌های زیر برای ساخت سؤال‌های آموزشی استفاده کن. اگر خلاصه نتایج برای پاسخ دقیق کافی نیست، سؤال نساز یا تعداد کمتری برگردان؛ جواب را حدس نزن. سؤال‌ها را عیناً از سایت‌ها کپی نکن؛ سؤال تازه و هم‌سطح بساز. هر سؤال باید دقیقاً ۴ گزینه داشته باشد و answer_index از صفر تا سه باشد. قالب: {{"questions":[{{"question":"...","options":["...","...","...","..."],"answer_index":0,"explanation":"..."}}]}}. تعداد هدف: {count}. پایه: {grade}. درس: {subject}. مبحث: {topic}.\nمنابع عمومی یافت‌شده:\n{source_text}'''
                result=parse_json(gemini(prompt,0.25,6500)); qs=[]
                for q in result.get('questions',[]):
                    if not isinstance(q,dict): continue
                    opts=q.get('options'); idx=q.get('answer_index')
                    if isinstance(q.get('question'),str) and isinstance(opts,list) and len(opts)==4 and isinstance(idx,int) and 0<=idx<=3:
                        qs.append({'question':q['question'],'options':[str(v) for v in opts],'answer_index':idx,'explanation':str(q.get('explanation',''))})
                return self.send_json(200,{'questions':qs[:count],'sources':sources,'notice':'سؤال‌ها با کمک خلاصه نتایج عمومی وب ساخته شده‌اند؛ لینک منابع را بررسی کن. این اتصال به بانک خصوصی یا API اختصاصی گاما و همیار نیست.'})
            return self.send_json(400,{'error':'نوع درخواست ناشناخته است.'})
        except ValueError as e: return self.send_json(400,{'error':str(e)})
        except Exception as e: return self.send_json(500,{'error':'خطای داخلی: '+str(e)[:400]})
    def log_message(self, fmt, *args): print(fmt % args)

if __name__=='__main__':
    print(f'NOVA AI listening on 0.0.0.0:{PORT}; model={MODEL}; key_configured={bool(API_KEY)}')
    ThreadingHTTPServer(('0.0.0.0',PORT),Handler).serve_forever()
