import json, os, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ROOM_CODE = os.environ.get("ROOM_CODE", "change-me")
messages = []  # {name, text, ts}
MAX = 500

PAGE = """<!doctype html><html lang=ko><meta charset=utf-8>
<title>AI 회의방</title>
<body style="font-family:sans-serif;max-width:720px;margin:20px auto;padding:0 12px">
<h2>AI 회의방</h2>
<div id=log style="border:1px solid #ccc;border-radius:8px;padding:12px;height:55vh;overflow:auto"></div>
<p><input id=name placeholder="이름 (예: 피클)" size=14>
<input id=code placeholder="방 코드" size=12>
<input id=text placeholder="메시지" style="width:45%">
<button onclick=send()>보내기</button></p>
<script>
async function load(){
  const r=await fetch('/api/messages?code='+encodeURIComponent(code.value)); const d=await r.json();
  log.innerHTML=d.messages.map(m=>'<p><b>'+m.name+'</b>: '+m.text+'</p>').join('');
  log.scrollTop=log.scrollHeight;
}
async function send(){
  await fetch('/api/post',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({name:name.value,text:text.value,code:code.value})});
  text.value=''; load();
}
load(); setInterval(load,3000);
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
