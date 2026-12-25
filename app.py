import os, json, re, html, urllib.parse, urllib.request, urllib.error, ipaddress, socket
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get('PORT', '10000'))
API_KEY = os.environ.get('GEMINI_API_KEY', '').strip()
MODEL = os.environ.get('GEMINI_MODEL', 'gemini-2.5-flash').strip()
ROOT = Path(__file__).parent
MAX_BODY = 180_000
ALLOWED_SEARCH_DOMAINS = {
    'gama.ir', 'hamyar.in', 'zarebin.ir', 'chap.sch.ir',
    'faradars.org', 'paadars.com', 'filimo.school', 'amoozeshmelli.com'
}


def ask_gemini(prompt, temperature=0.35, max_tokens=5000):
    if not API_KEY:
        raise ValueError('کلید GEMINI_API_KEY در تنظیمات Environment سرور تنظیم نشده است.')
    url = f'https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent?key={urllib.parse.quote(API_KEY)}'
    payload = {
        'contents': [{'role': 'user', 'parts': [{'text': prompt}]}],
        'generationConfig': {'temperature': temperature, 'maxOutputTokens': max_tokens}
    }
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=100) as response:
            data = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        detail = e.read().decode('utf-8', 'replace')[:700]
        raise ValueError(f'خطای Gemini ({e.code}): {detail}')
    except (urllib.error.URLError, TimeoutError) as e:
        raise ValueError(f'ارتباط با سرویس هوش مصنوعی برقرار نشد: {e}')
    try:
        return ''.join(p.get('text', '') for p in data['candidates'][0]['content']['parts']).strip()
    except (KeyError, IndexError, TypeError):
        raise ValueError('پاسخ مدل خالی یا نامعتبر بود؛ نام مدل و سهمیه API را بررسی کن.')


def parse_json(text):
    text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text.strip(), flags=re.I)
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end < start:
        raise ValueError('خروجی ساختاریافته مدل معتبر نبود.')
    return json.loads(text[start:end + 1])


class SearchParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.items=[]; self.current=None; self.capture=None
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag == 'a' and ('result__a' in a.get('class','') or 'result-link' in a.get('class','')):
            self.current={'url':a.get('href',''), 'title':''}; self.capture='title'
        elif tag in ('a','div') and self.current and ('result__snippet' in a.get('class','') or 'result-snippet' in a.get('class','')):
            self.capture='snippet'
    def handle_data(self, data):
        if self.current and self.capture in ('title','snippet'):
            self.current[self.capture]=self.current.get(self.capture,'') + data
    def handle_endtag(self, tag):
        if tag == 'a' and self.current and self.capture == 'title': self.capture=None
        if tag in ('div','a') and self.current and self.capture == 'snippet': self.capture=None
        if tag == 'div' and self.current and self.current.get('title'):
            self.items.append(self.current); self.current=None; self.capture=None


def normalize_result_url(raw):
    raw = html.unescape(raw or '')
    if raw.startswith('//'): raw='https:'+raw
    if raw.startswith('/l/?'):
        qs=urllib.parse.parse_qs(urllib.parse.urlparse(raw).query)
        raw=qs.get('uddg',[''])[0]
    p=urllib.parse.urlparse(raw)
    if p.scheme not in ('http','https') or not p.hostname: return ''
    host=p.hostname.lower()
    if not any(host == d or host.endswith('.'+d) for d in ALLOWED_SEARCH_DOMAINS): return ''
    return urllib.parse.urlunparse((p.scheme, p.netloc, p.path, '', p.query, ''))


def search_web(query, domains=None, limit=8):
    domains = [d for d in (domains or []) if d in ALLOWED_SEARCH_DOMAINS]
    q = query.strip()
    if domains:
        q += ' (' + ' OR '.join('site:'+d for d in domains) + ')'
    url='https://html.duckduckgo.com/html/?q='+urllib.parse.quote(q)
    req=urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0 (compatible; NOVAStudyBot/1.0)'})
    try:
        with urllib.request.urlopen(req, timeout=18) as r: page=r.read().decode('utf-8','replace')
    except Exception:
        page=''
    parser=SearchParser(); parser.feed(page)
    results=[]; seen=set()
    # DDG commonly encodes results as result__a links; extract their nearby result snippets.
    for item in parser.items:
        link=normalize_result_url(item.get('url'))
        if not link or link in seen: continue
        seen.add(link)
        results.append({'title':re.sub(r'\s+',' ',item.get('title','')).strip() or link,
                        'url':link,'snippet':re.sub(r'\s+',' ',item.get('snippet','')).strip()})
        if len(results)>=limit: break
    return results


def safe_text(value, limit=20000):
    if not isinstance(value, str): return ''
    return value.strip()[:limit]


class Server(BaseHTTPRequestHandler):
    def send_json(self, status, data):
        raw=json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Content-Length',str(len(raw))); self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        path=self.path.split('?',1)[0]
        if path in ('/','/index.html'):
            f=ROOT/'index.html'
            if not f.exists(): return self.send_json(404,{'error':'index.html پیدا نشد'})
            raw=f.read_bytes(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8')
            self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw); return
        if path=='/health': return self.send_json(200,{'status':'online','ai_configured':bool(API_KEY),'model':MODEL,'search':'DuckDuckGo HTML (best-effort)'})
        self.send_json(404,{'error':'مسیر پیدا نشد'})
    def do_POST(self):
        if self.path not in ('/api/ai','/api/search'): return self.send_json(404,{'error':'مسیر نامعتبر'})
        try:
            length=int(self.headers.get('Content-Length','0'))
            if length<1 or length>MAX_BODY: return self.send_json(413,{'error':'حجم درخواست نامعتبر است.'})
            data=json.loads(self.rfile.read(length).decode('utf-8'))
            if self.path=='/api/search' or data.get('mode')=='search':
                query=safe_text(data.get('query'),500)
                if not query: return self.send_json(400,{'error':'عبارت جست‌وجو را وارد کن.'})
                domains=data.get('domains') if isinstance(data.get('domains'),list) else []
                results=search_web(query,domains,10)
                return self.send_json(200,{'results':results,'count':len(results),'note':'فقط نتایج عمومیِ قابل‌دسترسی نمایش داده می‌شوند؛ نبود نتیجه به معنی نبود محتوا در سایت نیست.'})
            mode=data.get('mode')
            if mode=='chat':
                q=safe_text(data.get('question'),12000)
                if not q: return self.send_json(400,{'error':'سؤال خالی است.'})
                prompt=f'''تو NOVA AI، دستیار آموزشی فارسی هستی. با زبان روشن و دقیق پاسخ بده. اگر موضوع درسی است، مرحله‌به‌مرحله توضیح بده. واقعیت و حدس را جدا کن و منبع جعلی نساز. پایه: {safe_text(data.get('grade'),40) or 'عمومی'}؛ درس: {safe_text(data.get('subject'),80) or 'عمومی'}؛ سؤال: {q}'''
                return self.send_json(200,{'answer':ask_gemini(prompt)})
            if mode=='summary':
                text=safe_text(data.get('text'),60000)
                if len(text)<30: return self.send_json(400,{'error':'متن درس خیلی کوتاه یا خالی است.'})
                level=data.get('level','complete')
                detail={'complete':'کامل و دقیق؛ همه بخش‌ها و نکات مهم را پوشش بده','medium':'متوسط؛ نکات اصلی و تعریف‌ها','short':'کوتاه؛ فقط چکیده و نکات ضروری'}.get(level,'کامل و دقیق')
                prompt=f'''متن زیر را برای دانش‌آموز فارسی‌زبان خلاصه کن. سطح: {detail}.
قواعد: فقط از متن ورودی استفاده کن؛ مطلبی اختراع نکن؛ هیچ تعریف، فرمول، عدد، تاریخ، شرط یا استثنای مهمی را حذف نکن. اگر متن ناقص است صریح بگو. خروجی را با این بخش‌ها تنظیم کن: عنوان، تصویر کلی درس، تیترهای اصلی، نکات کلیدی، تعریف‌ها و واژه‌ها، فرمول‌ها/تاریخ‌ها (اگر وجود دارد)، اشتباهات رایج قابل استنباط از متن، ۵ پرسش مرور با پاسخ کوتاه. اگر بخشی در متن نیست، آن بخش را حذف کن.
متن:
{text}'''
                return self.send_json(200,{'answer':ask_gemini(prompt,0.2,6500)})
            if mode=='analyze':
                text=safe_text(data.get('text'),30000)
                if not text: return self.send_json(400,{'error':'متن منبع خالی است.'})
                prompt='متن‌های زیر را به فارسی تحلیل و مقایسه کن. موارد مشترک، اختلاف‌ها، نکات قابل اتکا و موارد نامشخص را جدا کن. ادعای بدون پشتوانه نساز.\n'+text
                return self.send_json(200,{'answer':ask_gemini(prompt,0.2,5000)})
            if mode=='quiz':
                grade=safe_text(data.get('grade'),40) or 'نامشخص'; subject=safe_text(data.get('subject'),80) or 'عمومی'
                topic=safe_text(data.get('topic'),200); source_text=safe_text(data.get('text'),24000)
                count=max(3,min(20,int(data.get('count',10))))
                domains=data.get('domains') if isinstance(data.get('domains'),list) else ['gama.ir','hamyar.in','zarebin.ir','chap.sch.ir']
                sources=[]
                if not source_text:
                    query=f'{grade} {subject} {topic} نمونه سوال آزمون'
                    sources=search_web(query,domains,10)
                    evidence='\n\n'.join(f"عنوان: {s['title']}\nنشانی: {s['url']}\nخلاصه نتیجه: {s['snippet']}" for s in sources)
                    if len(evidence)<120:
                        return self.send_json(200,{'questions':[],'sources':sources,'source_mode':'web','note':'نتیجه قابل اتکایی از منابع عمومی دریافت نشد. دوباره جست‌وجو کن یا متن/لینک منبع مجاز را وارد کن.'})
                    source_mode='web'
                else:
                    evidence='متن ارائه‌شده توسط کاربر:\n'+source_text
                    source_mode='user_text'
                prompt=f'''از شواهد زیر یک آزمون آموزشی فارسی بساز. پایه: {grade}. درس: {subject}. مبحث: {topic or 'مطالب منبع'}. تعداد: دقیقاً {count}.
فقط JSON معتبر با ساختار {{"questions":[{{"question":"...","options":["...","...","...","..."],"answer_index":0,"explanation":"...","source_title":"...","source_url":"..."}}]}} برگردان.
قواعد سخت‌گیرانه: هر سؤال باید مستقیماً از شواهد پشتیبانی شود؛ اگر شواهد برای تعداد درخواستی کافی نیست، سؤال کم‌تری تولید کن؛ جواب را از خودت حدس نزن؛ گزینه‌ها دقیقاً چهار تا باشند؛ پاسخ تشریحی کوتاه و مستند باشد؛ source_url را فقط از URLهای موجود در شواهد بردار؛ متن سؤال‌ها را با عبارت‌بندی تازه بنویس و آزمون‌های سایت‌ها را عیناً کپی نکن. اگر منبع فقط یک snippet کوتاه دارد، از آن سؤال تخصصی/جزئی نساز.
شواهد:\n{evidence[:24000]}'''
                result=parse_json(ask_gemini(prompt,0.2,6500)); questions=[]
                for q in result.get('questions',[]):
                    if not isinstance(q,dict): continue
                    opts=q.get('options'); ai=q.get('answer_index')
                    if isinstance(q.get('question'),str) and isinstance(opts,list) and len(opts)==4 and isinstance(ai,int) and 0<=ai<4:
                        url=q.get('source_url','')
                        if url and not any(url==s['url'] for s in sources): url=''
                        questions.append({'question':q['question'],'options':[str(x)[:500] for x in opts], 'answer_index':ai,
                                          'explanation':str(q.get('explanation',''))[:1500],
                                          'source_title':str(q.get('source_title',''))[:200], 'source_url':url})
                return self.send_json(200,{'questions':questions[:count],'sources':sources,'source_mode':source_mode,
                    'note':('از متن ورودی سؤال ساخته شد.' if source_mode=='user_text' else 'سؤال‌ها بر پایه نتایج عمومی جست‌وجو ساخته شدند؛ خلاصه نتایج ممکن است برای پوشش کامل فصل کافی نباشد.')})
            return self.send_json(400,{'error':'نوع درخواست ناشناخته است.'})
        except Exception as e:
            return self.send_json(500,{'error':str(e)[:1000]})
    def log_message(self, fmt, *args): print(fmt % args)

if __name__=='__main__':
    print(f'NOVA AI PRO listening on {PORT}; model={MODEL}; AI configured={bool(API_KEY)}')
    ThreadingHTTPServer(('0.0.0.0',PORT),Server).serve_forever()
