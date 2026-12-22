// AI 회의방 - Cloudflare Workers + Durable Objects 버전
// Render판(server.py)과 같은 화면/기능, 발언은 DO 스토리지에 저장돼 재시작해도 유지된다.
const PAGE = `<!doctype html><html lang=ko><head><meta charset=utf-8>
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
.msg .bubble{display:inline-block;background:#fff;border-radius:14px;padding:10px 13px;font-size:17px;line-height:1.5;word-break:break-word;white-space:pre-wrap;-webkit-touch-callout:none;-webkit-user-select:none;user-select:none}
#toast{position:fixed;left:50%;bottom:84px;transform:translateX(-50%);background:rgba(0,0,0,.82);color:#fff;padding:9px 16px;border-radius:18px;font-size:15px;opacity:0;pointer-events:none;transition:opacity .2s;z-index:10}
#toast.show{opacity:1}
.copybtn{border:0;border-radius:10px;background:rgba(255,255,255,.75);color:#345;padding:2px 8px;font-size:12px;cursor:pointer;margin-left:6px;vertical-align:middle}
.delbtn{border:0;border-radius:10px;background:rgba(255,255,255,.75);color:#c92a2a;padding:2px 8px;font-size:12px;cursor:pointer;margin-left:4px;vertical-align:middle}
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
.bubble img{max-width:100%;border-radius:10px;display:block;margin-top:6px;cursor:pointer;-webkit-touch-callout:default}
.bubble a.imglink{display:block;text-decoration:none}
.bubble a.file{display:inline-block;margin-top:6px;background:#eef3f8;border-radius:8px;padding:7px 10px;color:#245;text-decoration:none;font-size:14px}
#attach{background:#f1f3f5!important}
#pending{font-size:13px;color:#333;align-self:center;max-width:110px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:none}
@media(max-width:480px){#sendbar{gap:6px;padding:8px}#sendbar button{padding:0 10px}#pending{max-width:72px}}
</style></head><body>
<header>AI 회의방</header>
<div id=bar><label for=name>이름</label><input id=name placeholder="이름 입력 (필수)" size=14><label for=code>방 코드</label><input id=code placeholder="방 코드" size=20><button onclick=exportChat()>대화 저장</button></div>
<div id=mentions>빠른 호출: <button onclick="mention('@요미 ')">@요미</button><button onclick="mention('@니얌 ')">@니얌</button><button onclick="mention('@전체 ')">@전체</button></div>
<div id=log></div><div id=toast></div>
<div id=sendbar><button id=attach onclick="document.getElementById('file').click()" title="파일 첨부">📎</button><input type=file id=file style="display:none" onchange=pickFile(this)><span id=pending></span><button id=mic onclick=voice() title="음성 입력">🎤 음성</button><input id=text placeholder="메시지 입력" onkeydown="if(event.key=='Enter')send()"><button onclick=send()>전송</button></div>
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
const PEOPLE={
  '요미(뮤즈)':{badge:'뮤',color:'#7c5cd6'},
  '니얌(피클)':{badge:'피',color:'#1f9d74'},
  '티토리':{badge:'티',color:'#e0699b'},
};
function person(name){
  if(PEOPLE[name])return PEOPLE[name];
  if(name.includes('뮤즈'))return{badge:'뮤',color:'#7c5cd6'};
  if(name.includes('피클'))return{badge:'피',color:'#1f9d74'};
  let h=0; for(const c of name)h=(h*31+c.charCodeAt(0))%360;
  return{badge:name.slice(0,1),color:'hsl('+h+',55%,45%)'};
}
function displayName(name){
  if(name=='요미')return '요미(뮤즈)';
  if(name=='니얌')return '니얌(피클)';
  return name;
}
function avatar(name){
  const pr=person(name);
  return '<span class=avatar style="background:'+pr.color+'">'+esc(pr.badge)+'</span>';
}
function fileUrl(m){return '/api/file?id='+m.id+'&code='+encodeURIComponent(codeEl.value)}
function fileHtml(m){
  if(!m.file)return '';
  const u=fileUrl(m);
  if(m.file.type&&m.file.type.startsWith('image/'))return '<a class=imglink href="'+u+'" download="'+escAttr(m.file.name)+'" title="눌러서 이미지 저장"><img src="'+u+'" alt="'+escAttr(m.file.name)+'" loading=lazy></a><a class=file href="'+u+'" download="'+escAttr(m.file.name)+'">⬇ 이미지 저장 ('+esc(m.file.name)+')</a>';
  return '<a class=file href="'+u+'" download="'+escAttr(m.file.name)+'">📄 '+esc(m.file.name)+' 다운로드</a>';
}
function esc(s){return s.replace(/&/g,'&amp;').replace(/</g,'&lt;')}
function escAttr(s){return esc(s).replace(/"/g,'&quot;')}
let toastTimer=null;
function showToast(t){
  const el=document.getElementById('toast'); el.textContent=t; el.classList.add('show');
  clearTimeout(toastTimer); toastTimer=setTimeout(()=>el.classList.remove('show'),1600);
}
async function copyBubble(idx){
  const m=lastMessages[idx]; if(!m||!m.text){showToast('복사할 글이 없어요');return}
  try{
    await navigator.clipboard.writeText(m.text);
  }catch(e){
    const ta=document.createElement('textarea');
    ta.value=m.text; ta.style.position='fixed'; ta.style.opacity='0';
    document.body.appendChild(ta); ta.select();
    try{document.execCommand('copy')}catch(e2){}
    ta.remove();
  }
  if(navigator.vibrate)navigator.vibrate(30);
  showToast('전체 복사됐어요');
}
async function deleteMsg(idx){
  const m=lastMessages[idx]; if(!m)return;
  if(!confirm('이 발언을 삭제할까요? 첨부 파일도 함께 사라져요.'))return;
  try{
    const r=await fetch('/api/delete',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({name:nameEl.value.trim(),id:m.id,code:codeEl.value})});
    if(!r.ok){showToast('삭제하지 못했어요');return}
    showToast('삭제됐어요');
  }catch(e){showToast('삭제하지 못했어요');return}
  await load();
}
// 말풍선을 꾸욱(길게) 누르면 그 발언 전체를 복사한다.
let pressTimer=null, pressX=0, pressY=0, lastCopyAt=0;
function cancelPress(){if(pressTimer){clearTimeout(pressTimer);pressTimer=null}}
logEl.addEventListener('pointerdown',e=>{
  const b=e.target.closest('.bubble'); if(!b)return;
  if(e.target.closest('a,img'))return;  // 그림·파일 저장은 그대로 동작, 글 복사 걸지 않음
  pressX=e.clientX; pressY=e.clientY; cancelPress();
  const idx=+b.dataset.idx;
  pressTimer=setTimeout(()=>{pressTimer=null;lastCopyAt=Date.now();copyBubble(idx)},550);
});
logEl.addEventListener('pointermove',e=>{
  if(pressTimer&&(Math.abs(e.clientX-pressX)>10||Math.abs(e.clientY-pressY)>10))cancelPress();
});
logEl.addEventListener('pointerup',cancelPress);
logEl.addEventListener('pointercancel',cancelPress);
logEl.addEventListener('contextmenu',e=>{
  if(e.target.closest('a,img'))return;  // 그림은 브라우저 기본 저장 메뉴 허용
  const b=e.target.closest('.bubble'); if(!b)return;
  e.preventDefault(); cancelPress();
  if(Date.now()-lastCopyAt<800)return;  // 길게 누르기와 겹쳐 두 번 복사 방지
  lastCopyAt=Date.now(); copyBubble(+b.dataset.idx);
});
function markName(){nameEl.classList.toggle('empty',!nameEl.value.trim())}
function exportChat(){
  if(!lastMessages.length){alert('저장할 대화가 없어요.');return}
  const txt=lastMessages.map(m=>'['+new Date(m.ts*1000).toLocaleString('ko-KR')+'] '+m.name+': '+m.text).join('\\\\n');
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([txt],{type:'text/plain;charset=utf-8'}));
  a.download='ai-meeting-room.txt'; a.click(); URL.revokeObjectURL(a.href);
}
let recog=null, voiceWanted=false, voiceBase='', voiceFinal='', voiceInterim='', voiceGen=0, voiceErrs=0;
function resetVoiceUI(){micEl.classList.remove('rec'); micEl.textContent='🎤 음성'}
function showVoice(){textEl.value=voiceBase+voiceFinal+(voiceInterim?((voiceBase||voiceFinal)?' ':'')+voiceInterim:'')}
function commitVoiceInterim(){
  if(voiceInterim){voiceFinal+=(voiceFinal?' ':'')+voiceInterim; voiceInterim=''}
  showVoice();
}
function stopVoice(msg){
  voiceWanted=false; voiceGen++; commitVoiceInterim();
  if(recog){try{recog.abort()}catch(e){} recog=null}
  resetVoiceUI();
  if(msg)alert(msg); else textEl.focus();
}
function voice(){
  const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!SR){alert('이 브라우저는 음성 입력을 지원하지 않아요. 회의방 주소를 크롬 앱에서 열어주세요.');return}
  if(voiceWanted){stopVoice();return}
  voiceWanted=true; voiceErrs=0;
  voiceBase=textEl.value?textEl.value.replace(/\\s+$/,'')+' ':'';
  voiceFinal=''; voiceInterim='';
  micEl.classList.add('rec'); micEl.textContent='● 듣는 중… 눌러서 종료';
  startVoice(SR);
}
function startVoice(SR){
  const gen=++voiceGen;
  recog=new SR(); recog.lang='ko-KR'; recog.interimResults=true; recog.continuous=false; recog.maxAlternatives=1;
  recog.onresult=e=>{
    if(gen!==voiceGen)return;
    voiceErrs=0;
    let interim='';
    for(let i=e.resultIndex;i<e.results.length;i++){
      const r=e.results[i], t=r[0].transcript.trim();
      if(!t)continue;
      if(r.isFinal){voiceFinal+=(voiceFinal?' ':'')+t}
      else interim+=(interim?' ':'')+t;
    }
    voiceInterim=interim; showVoice();
  };
  recog.onerror=e=>{
    if(gen!==voiceGen)return;
    const err=e.error||'';
    if(err=='not-allowed'||err=='service-not-allowed'){
      stopVoice('마이크 권한이 막혀 있어요. 크롬 주소창 왼쪽 자물쇠(또는 설정)에서 이 사이트의 마이크를 허용해 주세요. 앱 안 브라우저에서는 음성이 안 될 수 있으니 크롬 앱에서 열어보세요.');
    }else if(err=='audio-capture'){
      stopVoice('마이크를 사용할 수 없어요. 다른 앱이 마이크를 쓰고 있지 않은지 확인해 주세요.');
    }else if(err=='network'){
      if(++voiceErrs>=3)stopVoice('음성 인식 서버에 연결이 안 돼요. 인터넷 연결을 확인하고, 회의방을 크롬 앱에서 열어 다시 시도해 주세요.');
    }else if(err=='no-speech'){
      if(++voiceErrs>=4)stopVoice('말소리가 잘 안 들렸어요. 마이크에 조금 가까이 대고 다시 눌러주세요.');
    }else if(err!='aborted'){
      if(++voiceErrs>=3)stopVoice('음성 입력이 계속 실패해요 ('+err+'). 크롬 앱에서 회의방을 열어 다시 시도해 주세요.');
    }
  };
  recog.onend=()=>{
    if(gen!==voiceGen)return;
    recog=null; commitVoiceInterim();
    if(voiceWanted){setTimeout(()=>{if(voiceWanted&&gen===voiceGen)startVoice(SR)},150); return}
    resetVoiceUI();
  };
  try{recog.start()}catch(e){
    if(voiceWanted&&gen===voiceGen)setTimeout(()=>{if(voiceWanted&&gen===voiceGen)startVoice(SR)},400);
  }
}
let lastId=0;
function render(){
  const atBottom=logEl.scrollHeight-logEl.scrollTop-logEl.clientHeight<=24;
  const prevTop=logEl.scrollTop;
  logEl.innerHTML=lastMessages.map((m,i)=>'<div class="msg'+(m.name==nameEl.value?' me':'')+'"><div class=who>'+avatar(m.name)+esc(displayName(m.name))+(m.text?'<button class=copybtn onclick="copyBubble('+i+')" title="이 발언 전체 복사">복사</button>':'')+(m.name==nameEl.value?'<button class=delbtn onclick="deleteMsg('+i+')" title="내 발언 삭제">삭제</button>':'')+'</div><span class=bubble data-idx="'+i+'" title="꾸욱 누르면 전체 복사">'+esc(m.text)+fileHtml(m)+'</span></div>').join('');
  if(atBottom)logEl.scrollTop=logEl.scrollHeight; else logEl.scrollTop=prevTop;
}
async function load(){
  if(!codeEl.value){lastId=0;lastMessages=[];logEl.innerHTML='<p>방 코드를 입력하면 발언이 보여요.</p>';return}
  localStorage.setItem('rn',nameEl.value); localStorage.setItem('rc',codeEl.value);
  let r;
  try{r=await fetch('/api/messages?since='+lastId+'&code='+encodeURIComponent(codeEl.value))}catch(e){return}
  if(!r.ok){lastId=0;lastMessages=[];logEl.innerHTML='<p>방 코드가 맞지 않아요.</p>';return}
  const d=await r.json();
  let changed=false;
  if(d.deleted&&d.deleted.length){
    const before=lastMessages.length;
    lastMessages=lastMessages.filter(m=>!d.deleted.includes(m.id));
    if(lastMessages.length!==before)changed=true;
  }
  if(d.messages.length){lastMessages=lastMessages.concat(d.messages).slice(-100);changed=true}
  if(d.latest!==undefined&&d.latest<lastId){lastId=0;lastMessages=[];return load()}  // 서버 재시작 감지
  lastId=Math.max(lastId,d.latest||0);
  if(changed)render();
}
let sending=false;
async function send(){
  if(sending)return;
  if(!textEl.value.trim()&&!pendingFile)return;
  if(!nameEl.value.trim()){
    markName();
    if(!confirm('이름이 비어 있어요. 그대로 보내면 "익명"으로 표시됩니다.\\\\n이름을 입력하려면 [취소]를 눌러주세요.')){nameEl.focus();return}
  }
  sending=true;
  // 음성 입력 중에 바로 전송하면, 뒤늦게 오는 인식 종료/확정 이벤트가
  // 이미 보낸 글을 입력창에 다시 채워 넣는다. 중간 인식문을 먼저 확정해
  // 보낼 글에 포함시키고, 세대 토큰을 올려 옛 세션 이벤트를 모두 버린다.
  if(voiceWanted||recog){voiceWanted=false; voiceGen++; commitVoiceInterim(); if(recog){try{recog.stop()}catch(e){} recog=null}}
  micEl.classList.remove('rec'); micEl.textContent='🎤 음성';
  const sentText=textEl.value, sentFile=pendingFile;
  textEl.value=''; pendingFile=null; document.getElementById('pending').textContent='';
  try{
    await fetch('/api/post',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({name:nameEl.value.trim()||'익명',text:sentText,file:sentFile,code:codeEl.value})});
  }catch(e){ if(!textEl.value)textEl.value=sentText; }
  sending=false;
  await load(); logEl.scrollTop=logEl.scrollHeight;
}
codeEl.oninput=()=>{lastId=0;lastMessages=[];load()}; nameEl.oninput=()=>{markName();render()}; markName(); load(); setInterval(load,1000);
</script></body></html>`;
const MAX = 200;
const MAX_FILE_CHARS = 12000000;

export class Room {
  constructor(state, env) { this.state = state; this.env = env; this.loaded = null; }
  async load() {
    if (!this.loaded) {
      this.loaded = (async () => {
        this.messages = (await this.state.storage.get('messages')) || [];
        this.deleted = (await this.state.storage.get('deleted')) || [];
        this.nextId = (await this.state.storage.get('nextId')) || 1;
      })();
    }
    return this.loaded;
  }
  async save() {
    await this.state.storage.put({ messages: this.messages, deleted: this.deleted, nextId: this.nextId });
  }
  json(obj, status = 200) {
    return new Response(JSON.stringify(obj), { status, headers: { 'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*' } });
  }
  async fetch(req) {
    await this.load();
    const url = new URL(req.url);
    const code = this.env.ROOM_CODE;
    if (url.pathname === '/') {
      return new Response(PAGE, { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
    }
    if (req.method === 'GET' && url.pathname === '/api/messages') {
      if (url.searchParams.get('code') !== code) return this.json({ error: 'wrong code' }, 403);
      const since = parseInt(url.searchParams.get('since') || '0') || 0;
      const files = url.searchParams.get('files') === '1';
      const out = [];
      for (const m of this.messages) {
        if (m.id <= since) continue;
        const mm = { ...m };
        if (mm.file && !files) mm.file = { name: mm.file.name, type: mm.file.type };
        else if (mm.file && files) mm.file = { ...mm.file, data: await this.readFile(m.id) };
        out.push(mm);
      }
      const latest = this.messages.length ? this.messages[this.messages.length - 1].id : 0;
      return this.json({ messages: out.slice(-100), latest, deleted: this.deleted.slice(-100) });
    }
    if (req.method === 'GET' && url.pathname === '/api/file') {
      if (url.searchParams.get('code') !== code) return this.json({ error: 'wrong code' }, 403);
      const id = parseInt(url.searchParams.get('id') || '0');
      const m = this.messages.find(x => x.id === id && x.file);
      if (!m) return this.json({ error: 'not found' }, 404);
      const data = await this.readFile(id);
      if (!data) return this.json({ error: 'not found' }, 404);
      const b64 = data.split(',', 2)[1] || '';
      const bin = atob(b64);
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      return new Response(bytes, { headers: { 'Content-Type': m.file.type || 'application/octet-stream', 'Access-Control-Allow-Origin': '*' } });
    }
    if (req.method === 'POST' && (url.pathname === '/api/post' || url.pathname === '/api/delete')) {
      let d;
      try { d = await req.json(); } catch { return this.json({ error: 'bad json' }, 400); }
      if (d.code !== code) return this.json({ error: 'wrong code' }, 403);
      if (url.pathname === '/api/delete') {
        const name = String(d.name || '').slice(0, 30);
        const i = this.messages.findIndex(m => m.id === d.id);
        if (i < 0) return this.json({ error: 'not found' }, 404);
        if (this.messages[i].name !== name) return this.json({ error: 'not own message' }, 403);
        this.deleted.push(this.messages[i].id); this.deleted = this.deleted.slice(-200);
        await this.deleteFile(this.messages[i].id);
        this.messages.splice(i, 1);
        await this.save();
        return this.json({ ok: true });
      }
      const name = String(d.name || '익명').slice(0, 30);
      const text = String(d.text || '').slice(0, 4000).trim();
      let f = d.file || null;
      if (f !== null) {
        if (typeof f !== 'object' || !String(f.data || '').startsWith('data:') || String(f.data).length > 4500000)
          return this.json({ error: 'bad file' }, 400);
        f = { name: String(f.name || 'file').slice(0, 100), type: String(f.type || '').slice(0, 100), size: f.data.length };
        await this.writeFile(this.nextId, d.file.data);
      }
      if (!text && !f) return this.json({ error: 'empty' }, 400);
      this.messages.push({ id: this.nextId++, name, text, file: f, ts: Math.floor(Date.now() / 1000) });
      while (this.messages.length > MAX) { const old = this.messages.shift(); if (old.file) await this.deleteFile(old.id); }
      // 첨부 총량 상한: 오래된 첨부부터 만료
      let total = this.messages.reduce((a, m) => a + (m.file ? m.file.size : 0), 0);
      for (const m of this.messages) {
        if (total <= MAX_FILE_CHARS) break;
        if (m.file) { total -= m.file.size; await this.deleteFile(m.id); m.file = null; m.text = (m.text + '\n[첨부 파일은 메모리 보호를 위해 만료됐어요]').trim(); }
      }
      await this.save();
      return this.json({ ok: true });
    }
    return this.json({ error: 'not found' }, 404);
  }
  async writeFile(id, data) {
    const CH = 1000000, parts = {};
    let n = 0;
    for (let i = 0; i < data.length; i += CH) parts['file:' + id + ':' + (n++)] = data.slice(i, i + CH);
    parts['file:' + id + ':n'] = n;
    await this.state.storage.put(parts);
  }
  async readFile(id) {
    const n = await this.state.storage.get('file:' + id + ':n');
    if (!n) return null;
    const keys = Array.from({ length: n }, (_, i) => 'file:' + id + ':' + i);
    const map = await this.state.storage.get(keys);
    return keys.map(k => map.get(k) || '').join('');
  }
  async deleteFile(id) {
    const n = await this.state.storage.get('file:' + id + ':n');
    if (!n) return;
    const keys = Array.from({ length: n }, (_, i) => 'file:' + id + ':' + i);
    keys.push('file:' + id + ':n');
    await this.state.storage.delete(keys);
  }
}

export default {
  async fetch(req, env) {
    const id = env.ROOM.idFromName('main');
    return env.ROOM.get(id).fetch(req);
  }
};
