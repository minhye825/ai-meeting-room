import json, os, time, threading
import urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ROOM_CODE = os.environ.get("ROOM_CODE", "change-me")
messages = []  # {name, text, file, ts}
MAX = 500

_lock = threading.RLock()
_gemini_busy = False
_gemini_last_call = 0.0


def _append(name, text, file=None):
    with _lock:
        messages.append({"name": name, "text": text, "file": file, "ts": int(time.time())})
        del messages[:-MAX]


def _gemini_reply():
    """@제미나이 호출에 답한다.

    키는 환경변수 GEMINI_API_KEY로만 읽고 로그·화면·응답에 찍지 않는다.
    첨부 파일은 보내지 않고 최근 텍스트 발언만 전송한다.
    """
    global _gemini_busy
    try:
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not key:
            _append("제미나이", "서버 환경변수에 연결 키가 없어 아직 답할 수 없어요. 키를 등록한 뒤 다시 불러 주세요.")
            return
        with _lock:
            recent = list(messages[-12:])
        lines = []
        for m in recent:
            if m.get("text"):
                lines.append(f"{m['name']}: {m['text'][:600]}")
            elif m.get("file"):
                lines.append(f"{m['name']}: [첨부 파일 — 전송하지 않음]")
        prompt = (
            "당신은 AI 회의방에 참여한 '제미나이'입니다. 역할은 조사·검수입니다: "
            "블로그 키워드·소재 조사, 문안 검수·교정, 다른 AI와 다른 시각의 의견 제시.\n"
            "무료 등급 호출 한도를 아끼기 위해 한국어로 반드시 2~3문장, 300자 이내로 짧게 답하세요. "
            "실시간 검색을 한 것처럼 말하지 말고, "
            "현재 사실·수치·규정은 확인이 필요하다고 표시하세요. "
            "개인정보나 비밀정보를 묻거나 반복하지 마세요.\n\n"
            "최근 회의방 텍스트 발언:\n" + "\n".join(lines) +
            "\n\n위 맥락에서 마지막으로 당신을 호출한 요청에 답하세요."
        )
        configured = os.environ.get("GEMINI_MODEL", "").strip()
        models = [configured] if configured else [
            "gemini-2.5-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-2.0-flash",
        ]
        for i, model in enumerate(models):
            # 답변 자체는 프롬프트로 2~3문장·300자 이내로 제한하되,
            # 생각 과정이 출력 상한을 먹어 답이 끊기지 않게 한다:
            # 2.5 계열은 생각을 끄고, 그 외 모델은 상한만 넉넉히 둔다.
            gen = {"maxOutputTokens": 800, "temperature": 0.7}
            if model.startswith("gemini-2.5"):
                gen["thinkingConfig"] = {"thinkingBudget": 0}
            data = None
            for attempt in range(2):
                payload = json.dumps({
                    "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "generationConfig": gen,
                }, ensure_ascii=False).encode()
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                req = urllib.request.Request(
                    url, data=payload,
                    headers={"Content-Type": "application/json", "x-goog-api-key": key},
                )
                try:
                    with urllib.request.urlopen(req, timeout=60) as r:
                        data = json.loads(r.read().decode("utf-8", "replace"))
                    break
                except urllib.error.HTTPError as e:
                    if e.code == 400 and "thinkingConfig" in gen and attempt == 0:
                        gen = {k: v for k, v in gen.items() if k != "thinkingConfig"}
                        continue  # 생각 끄기를 지원하지 않으면 빼고 한 번만 재시도
                    if e.code == 404 and i < len(models) - 1:
                        data = None
                        break  # 모델이 없으면 다음 후보로
                    _append("제미나이", f"호출에 실패했어요 (오류 {e.code}). 잠시 후 다시 불러 주세요.")
                    return
                except Exception:
                    _append("제미나이", "호출 중 연결 문제가 생겼어요. 잠시 후 다시 불러 주세요.")
                    return
            if data is None:
                continue
            parts = []
            for cand in data.get("candidates", []):
                for part in cand.get("content", {}).get("parts", []):
                    if part.get("text") and not part.get("thought"):
                        parts.append(part["text"])
            text = "\n".join(parts).strip()
            _append("제미나이", text[:700] if text else "답을 만들지 못했어요. 질문을 조금 바꿔 다시 불러 주세요.")
            return
    finally:
        with _lock:
            _gemini_busy = False


def _maybe_call_gemini(name, text):
    """줄 맨 앞에서 @제미나이로 부를 때만 응답한다(언급만으로는 끼어들지 않음)."""
    global _gemini_busy, _gemini_last_call
    if name.strip().startswith("제미나이"):
        return
    if not any(line.lstrip().startswith("@제미나이") for line in text.splitlines()):
        return
    now = time.time()
    with _lock:
        if _gemini_busy or now - _gemini_last_call < 10:
            _append("제미나이", "지금 답을 준비 중이거나 방금 호출됐어요. 잠시 후 다시 불러 주세요.")
            return
        _gemini_busy = True
        _gemini_last_call = now
    threading.Thread(target=_gemini_reply, daemon=True).start()

PAGE = """<!doctype html><html lang=ko><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>AI 회의방</title>
<style>
body{font-family:sans-serif;margin:0;background:#b2c7d9}
header{background:#a8bdd0;padding:12px 16px;font-weight:bold;font-size:18px}
#bar{padding:8px 12px;background:#9db4c8;display:flex;gap:6px;flex-wrap:wrap;align-items:center}
#bar label{font-weight:bold;font-size:15px}
#bar input{padding:9px;border:2px solid transparent;border-radius:8px;font-size:15px}
#name{font-weight:bold}
#name.empty{border-color:#e03131;background:#fff5f5}
#bar button{padding:9px 12px;border:0;border-radius:8px;background:#fff;font-size:14px;cursor:pointer}
#log{padding:14px 14px 110px;height:calc(100vh - 200px);overflow:auto;box-sizing:border-box}
.msg{margin:10px 0;max-width:82%}
.msg .who{font-size:13px;color:#333;margin-bottom:3px}
.msg .bubble{display:inline-block;background:#fff;border-radius:14px;padding:10px 13px;font-size:17px;line-height:1.5;word-break:break-word}
.msg.me{margin-left:auto;text-align:right}
.msg.me .bubble{background:#fee500}
#sendbar{position:fixed;bottom:0;left:0;right:0;background:#fff;padding:10px;display:flex;gap:8px}
#text{flex:1;min-width:0;padding:11px;border:1px solid #ddd;border-radius:10px;font-size:16px}
#sendbar button{flex:none;background:#fee500;border:0;border-radius:10px;padding:0 14px;font-weight:bold;font-size:15px;cursor:pointer}
#mic{background:#e7f5ff!important}
#mic.rec{background:#ffe3e3!important;color:#c92a2a}
#mentions{padding:6px 12px;background:#9db4c8;display:flex;gap:6px;align-items:center;font-size:13px}
#mentions button{border:0;border-radius:14px;padding:5px 11px;background:#5b7a99;color:#fff;cursor:pointer;font-size:13px}
.avatar{display:inline-flex;width:26px;height:26px;border-radius:8px;color:#fff;font-weight:bold;align-items:center;justify-content:center;font-size:13px;margin-right:5px;vertical-align:middle}
.bubble img{max-width:100%;border-radius:10px;display:block;margin-top:6px}
.bubble a.file{display:inline-block;margin-top:6px;background:#eef3f8;border-radius:8px;padding:7px 10px;color:#245;text-decoration:none;font-size:14px}
#attach{background:#f1f3f5!important}
#pending{font-size:13px;color:#333;align-self:center}
</style></head><body>
<header>AI 회의방</header>
<div id=bar><label for=name>이름</label><input id=name placeholder="이름 입력 (필수)" size=14><label for=code>방 코드</label><input id=code placeholder="방 코드" size=20><button onclick=exportChat()>대화 저장</button></div>
<div id=mentions>빠른 호출: <button onclick="mention('@요미 ')">@요미</button><button onclick="mention('@니얌 ')">@니얌</button><button onclick="mention('@제미나이 ')">@제미나이</button><button onclick="mention('@전체 ')">@전체</button><span>제미나이는 줄 맨 앞에서 호출할 때만 답해요</span></div>
<div id=log></div>
<div id=sendbar><button id=attach onclick="document.getElementById('file').click()" title="파일 첨부">📎</button><input type=file id=file style="display:none" onchange=pickFile(this)><span id=pending></span><button id=mic onclick=voice() title="음성 입력">🎤 음성</button><input id=text placeholder="메시지 입력 (제미나이는 줄 맨 앞에서 @제미나이로 호출)" onkeydown="if(event.key=='Enter')send()"><button onclick=send()>전송</button></div>
<script>
const nameEl=document.getElementById('name'), codeEl=document.getElementById('code'), textEl=document.getElementById('text'), logEl=document.getElementById('log'), micEl=document.getElementById('mic');
nameEl.value=localStorage.getItem('rn')||''; codeEl.value=localStorage.getItem('rc')||'';
let lastMessages=[], pendingFile=null;
function mention(t){textEl.value=t+textEl.value;textEl.focus()}
function pickFile(inp){
  const f=inp.files[0]; if(!f)return;
  if(f.size>3*1024*1024){alert('파일은 3MB 이하만 첨부할 수 있어요.');inp.value='';return}
  const r=new FileReader();
  r.onload=()=>{pendingFile={name:f.name,type:f.type,data:r.result};document.getElementById('pending').textContent='📎 '+f.name};
  r.readAsDataURL(f); inp.value='';
}
function avatar(name){
  let h=0; for(const c of name)h=(h*31+c.charCodeAt(0))%360;
  return '<span class=avatar style="background:hsl('+h+',55%,45%)">'+esc(name.slice(0,1))+'</span>';
}
function fileHtml(m){
  if(!m.file)return '';
  if(m.file.type&&m.file.type.startsWith('image/'))return '<img src="'+m.file.data+'">';
  return '<a class=file href="'+m.file.data+'" download="'+esc(m.file.name)+'">📄 '+esc(m.file.name)+' 다운로드</a>';
}
function esc(s){return s.replace(/&/g,'&amp;').replace(/</g,'&lt;')}
function markName(){nameEl.classList.toggle('empty',!nameEl.value.trim())}
function exportChat(){
  if(!lastMessages.length){alert('저장할 대화가 없어요.');return}
  const txt=lastMessages.map(m=>'['+new Date(m.ts*1000).toLocaleString('ko-KR')+'] '+m.name+': '+m.text).join('\\n');
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([txt],{type:'text/plain;charset=utf-8'}));
  a.download='ai-meeting-room.txt'; a.click(); URL.revokeObjectURL(a.href);
}
let recog=null;
function voice(){
  const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!SR){alert('이 브라우저는 음성 입력을 지원하지 않아요. 크롬이나 엣지에서 열어주세요.');return}
  if(recog){recog._stop=true;recog.stop();return}
  recog=new SR(); recog.lang='ko-KR'; recog.interimResults=true; recog.continuous=true;
  let base=textEl.value?textEl.value.replace(/\\s+$/,'')+' ':'';
  micEl.classList.add('rec'); micEl.textContent='● 듣는 중… 눌러서 종료';
  recog.onresult=e=>{
    let s=''; for(const r of e.results)s+=r[0].transcript;
    textEl.value=base+s;
  };
  recog.onerror=e=>{if(e.error=='not-allowed')alert('마이크 권한을 허용해 주세요.')};
  recog.onend=()=>{
    if(recog&&!recog._stop){base=textEl.value?textEl.value.replace(/\\s+$/,'')+' ':'';try{recog.start();return}catch(e){}}
    recog=null;micEl.classList.remove('rec');micEl.textContent='🎤 음성';textEl.focus()
  };
  recog.start();
}
async function load(){
  if(!codeEl.value){load._sig='';logEl.innerHTML='<p>방 코드를 입력하면 발언이 보여요.</p>';return}
  localStorage.setItem('rn',nameEl.value); localStorage.setItem('rc',codeEl.value);
  const r=await fetch('/api/messages?code='+encodeURIComponent(codeEl.value));
  if(!r.ok){load._sig='';logEl.innerHTML='<p>방 코드가 맞지 않아요.</p>';return}
  const d=await r.json();
  const sig=nameEl.value+'\\n'+JSON.stringify(d.messages);
  if(sig===load._sig)return;  // 변화 없으면 다시 그리지 않아 읽던 위치가 튀지 않음
  load._sig=sig;
  // 이미 맨 아래에 있을 때만 새 메시지를 따라 내려가고, 위에서 읽는 중이면 그 자리에 고정
  const atBottom=logEl.scrollHeight-logEl.scrollTop-logEl.clientHeight<=24;
  const prevTop=logEl.scrollTop;
  lastMessages=d.messages;
  logEl.innerHTML=d.messages.map(m=>'<div class="msg'+(m.name==nameEl.value?' me':'')+'"><div class=who>'+avatar(m.name)+esc(m.name)+'</div><span class=bubble>'+esc(m.text)+fileHtml(m)+'</span></div>').join('');
  if(atBottom)logEl.scrollTop=logEl.scrollHeight; else logEl.scrollTop=prevTop;
}
async function send(){
  if(!textEl.value.trim()&&!pendingFile)return;
  if(!nameEl.value.trim()){
    markName();
    if(!confirm('이름이 비어 있어요. 그대로 보내면 "익명"으로 표시됩니다.\\n이름을 입력하려면 [취소]를 눌러주세요.')){nameEl.focus();return}
  }
  await fetch('/api/post',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({name:nameEl.value.trim()||'익명',text:textEl.value,file:pendingFile,code:codeEl.value})});
  textEl.value=''; pendingFile=null; document.getElementById('pending').textContent=''; await load(); logEl.scrollTop=logEl.scrollHeight;
}
codeEl.oninput=load; nameEl.oninput=()=>{markName();load()}; markName(); load(); setInterval(load,1000);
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
        text = str(d.get("text", ""))[:4000].strip()
        f = d.get("file")
        if f is not None:
            if not isinstance(f, dict) or not str(f.get("data", "")).startswith("data:") or len(str(f.get("data", ""))) > 4_500_000:
                return self._send('{"error":"bad file"}', status=400)
            f = {"name": str(f.get("name", "file"))[:100], "type": str(f.get("type", ""))[:100], "data": f["data"]}
        if not text and not f:
            return self._send('{"error":"empty"}', status=400)
        _append(name, text, f)
        _maybe_call_gemini(name, text)
        self._send('{"ok":true}')
    def log_message(self, *a): pass

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
