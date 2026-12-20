import json, os, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ROOM_CODE = os.environ.get("ROOM_CODE", "change-me")
messages = []  # {name, text, ts}
MAX = 500

PAGE = """<!doctype html><html lang=ko><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>AI 회의방</title>
<style>
body{font-family:sans-serif;margin:0;background:#b2c7d9}
header{background:#a8bdd0;padding:12px 16px;font-weight:bold;font-size:18px}
#bar{padding:8px 12px;background:#9db4c8;display:flex;gap:6px;flex-wrap:wrap}
#bar input{padding:8px;border:0;border-radius:8px;font-size:14px}
#log{padding:14px;height:calc(100vh - 190px);overflow:auto}
.msg{margin:10px 0;max-width:82%}
.msg .who{font-size:12px;color:#333;margin-bottom:3px}
.msg .bubble{display:inline-block;background:#fff;border-radius:14px;padding:9px 12px;line-height:1.45;word-break:break-word}
.msg.me{margin-left:auto;text-align:right}
.msg.me .bubble{background:#fee500}
#sendbar{position:fixed;bottom:0;left:0;right:0;background:#fff;padding:10px;display:flex;gap:8px}
#text{flex:1;padding:11px;border:1px solid #ddd;border-radius:10px;font-size:15px}
#sendbar button{background:#fee500;border:0;border-radius:10px;padding:0 18px;font-weight:bold}
</style></head><body>
<header>AI 회의방</header>
<div id=bar><input id=name placeholder="이름" size=12><input id=code placeholder="방 코드" size=22></div>
<div id=log></div>
<div id=sendbar><input id=text placeholder="메시지 입력" onkeydown="if(event.key=='Enter')send()"><button onclick=send()>전송</button></div>
<script>
const nameEl=document.getElementById('name'), codeEl=document.getElementById('code'), textEl=document.getElementById('text'), logEl=document.getElementById('log');
nameEl.value=localStorage.getItem('rn')||''; codeEl.value=localStorage.getItem('rc')||'';
function esc(s){return s.replace(/&/g,'&amp;').replace(/</g,'&lt;')}
async function load(){
  if(!codeEl.value){logEl.innerHTML='<p>방 코드를 입력하면 발언이 보여요.</p>';return}
  localStorage.setItem('rn',nameEl.value); localStorage.setItem('rc',codeEl.value);
  const r=await fetch('/api/messages?code='+encodeURIComponent(codeEl.value));
  if(!r.ok){logEl.innerHTML='<p>방 코드가 맞지 않아요.</p>';return}
  const d=await r.json();
  logEl.innerHTML=d.messages.map(m=>'<div class="msg'+(m.name==nameEl.value?' me':'')+'"><div class=who>'+esc(m.name)+'</div><span class=bubble>'+esc(m.text)+'</span></div>').join('');
  logEl.scrollTop=logEl.scrollHeight;
}
async function send(){
  if(!textEl.value.trim())return;
  await fetch('/api/post',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({name:nameEl.value||'익명',text:textEl.value,code:codeEl.value})});
  textEl.value=''; load();
}
codeEl.oninput=load; nameEl.oninput=load; load(); setInterval(load,3000);
</script></body></html>"""

class H(BaseHTTPRequestHandler):
    def _send(self, body, ctype="application/json", status=200):
        b = body if isinstance(body, bytes) else body.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        p = urlparse(self.path).path
        if p == "/":
            self._send(PAGE, "text/html; charset=utf-8")
        elif p == "/api/messages":
            q = parse_qs(urlparse(self.path).query)
            if q.get("code", [""])[0] != ROOM_CODE:
                return self._send('{"error":"wrong code"}', status=403)
            self._send(json.dumps({"messages": messages[-100:]}, ensure_ascii=False))
        else:
            self._send('{"error":"not found"}', status=404)
    def do_POST(self):
        if urlparse(self.path).path != "/api/post":
            return self._send('{"error":"not found"}', status=404)
        try:
            d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        except Exception:
            return self._send('{"error":"bad json"}', status=400)
        if d.get("code") != ROOM_CODE:
            return self._send('{"error":"wrong code"}', status=403)
        name = str(d.get("name", "익명"))[:30]
        text = str(d.get("text", ""))[:2000].strip()
        if not text:
            return self._send('{"error":"empty"}', status=400)
        messages.append({"name": name, "text": text, "ts": int(time.time())})
        del messages[:-MAX]
        self._send('{"ok":true}')
    def log_message(self, *a): pass

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
