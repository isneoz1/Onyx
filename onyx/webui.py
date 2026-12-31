"""A tiny local web UI, standard-library only.

``onyx serve`` (or ``onyx --web``) starts an HTTP server bound to localhost that
serves a single-page chat and streams the agent's reply token-by-token over
Server-Sent Events. No framework, no websockets, no build step.

It drives the same :class:`~onyx.agent.Agent` as the terminal. One turn runs at
a time (guarded by a lock). It binds to 127.0.0.1 by default; do not expose it
to a network without putting your own authentication in front of it.
"""

from __future__ import annotations

import json
import queue
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__
from .ui import BaseUI

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Onyx</title>
<style>
  :root{--bg:#0d0d12;--panel:#15151f;--ink:#e8e8f0;--dim:#8a8a9a;--accent:#8b5cf6;--ok:#22c55e;--err:#ef4444}
  *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 ui-monospace,Menlo,Consolas,monospace}
  header{padding:14px 20px;border-bottom:1px solid #22222e;display:flex;align-items:center;gap:12px}
  header b{color:var(--accent);letter-spacing:.2em} header span{color:var(--dim);font-size:12px}
  #log{max-width:900px;margin:0 auto;padding:20px;display:flex;flex-direction:column;gap:14px}
  .msg{padding:12px 14px;border-radius:10px;white-space:pre-wrap;word-wrap:break-word}
  .user{background:#1b1b27;border:1px solid #2a2a3a}
  .assistant{background:var(--panel);border:1px solid #23232f}
  .tool{background:#121820;border:1px solid #1f2a1f;color:#bfe3bf;font-size:13px}
  .err{border-color:var(--err);color:#ffd4d4}
  .role{color:var(--dim);font-size:11px;text-transform:uppercase;letter-spacing:.15em;margin-bottom:6px}
  form{position:sticky;bottom:0;background:linear-gradient(transparent,var(--bg) 25%);padding:16px;max-width:900px;margin:0 auto;display:flex;gap:10px}
  textarea{flex:1;background:var(--panel);color:var(--ink);border:1px solid #2a2a3a;border-radius:10px;padding:12px;resize:vertical;font:inherit}
  button{background:var(--accent);color:#0d0d12;border:0;border-radius:10px;padding:0 20px;font-weight:700;cursor:pointer}
  button:disabled{opacity:.5;cursor:default}
</style></head>
<body>
<header><b>◼ ONYX</b><span>v__VERSION__ · created by NeoZ</span></header>
<div id="log"></div>
<form id="f"><textarea id="m" rows="2" placeholder="Ask Onyx to build or change something…"></textarea>
<button id="s">Send</button></form>
<script>
const log=document.getElementById('log'),f=document.getElementById('f'),m=document.getElementById('m'),s=document.getElementById('s');
function add(cls,role,text){const d=document.createElement('div');d.className='msg '+cls;
  d.innerHTML='<div class=role>'+role+'</div>';const b=document.createElement('div');b.textContent=text;d.appendChild(b);log.appendChild(d);
  window.scrollTo(0,document.body.scrollHeight);return b;}
f.onsubmit=e=>{e.preventDefault();const q=m.value.trim();if(!q)return;m.value='';s.disabled=true;
  add('user','you',q);let cur=null;
  const es=new EventSource('/api/stream?q='+encodeURIComponent(q));
  es.onmessage=ev=>{const d=JSON.parse(ev.data);
    if(d.type==='text'){if(!cur)cur=add('assistant','onyx','');cur.textContent+=d.text;window.scrollTo(0,document.body.scrollHeight);}
    else if(d.type==='tool')add('tool','tool · '+d.name,JSON.stringify(d.args));
    else if(d.type==='tool_result')add('tool'+(d.ok?'':' err'),(d.ok?'✓ ':'✗ ')+d.name,d.content);
    else if(d.type==='error')add('msg err','error',d.message);
    else if(d.type==='done'){es.close();s.disabled=false;cur=null;}};
  es.onerror=()=>{es.close();s.disabled=false;};};
m.addEventListener('keydown',e=>{if(e.key==='Enter'&&(e.metaKey||e.ctrlKey))f.requestSubmit();});
</script></body></html>"""


class QueueUI(BaseUI):
    """A UI that pushes events onto a queue for the SSE endpoint to drain."""

    quiet = False
    plain = True

    def __init__(self) -> None:
        self.q: queue.Queue = queue.Queue()

    def reset(self) -> queue.Queue:
        self.q = queue.Queue()
        return self.q

    def assistant_text(self, delta: str) -> None:
        self.q.put({"type": "text", "text": delta})

    def tool_call(self, name: str, args: dict) -> None:
        self.q.put({"type": "tool", "name": name, "args": args})

    def tool_result(self, name: str, content: str, ok: bool = True) -> None:
        self.q.put({"type": "tool_result", "name": name, "content": content[:4000], "ok": ok})

    def error(self, msg: str) -> None:
        self.q.put({"type": "error", "message": msg})

    def confirm(self, kind: str, detail: str) -> bool:
        # Non-interactive surface: honour the app's assume_yes via approval.
        return False


def _make_handler(app, ui: QueueUI, lock: threading.Lock):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # silence default logging
            pass

        def do_GET(self):
            parsed = urllib.parse.urlsplit(self.path)
            if parsed.path in ("/", "/index.html"):
                body = PAGE.replace("__VERSION__", __version__).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif parsed.path == "/api/stream":
                self._stream(urllib.parse.parse_qs(parsed.query).get("q", [""])[0])
            else:
                self.send_error(404)

        def _stream(self, message: str):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            if not message.strip():
                self._emit({"type": "done"})
                return
            with lock:
                q = ui.reset()
                done = threading.Event()

                def _run():
                    try:
                        app.agent.run_turn(message)
                    except Exception as exc:  # pragma: no cover
                        q.put({"type": "error", "message": str(exc)})
                    finally:
                        done.set()

                threading.Thread(target=_run, daemon=True).start()
                while True:
                    try:
                        item = q.get(timeout=0.2)
                        self._emit(item)
                    except queue.Empty:
                        if done.is_set() and q.empty():
                            break
                try:
                    app.save_session()
                except Exception:
                    pass
            self._emit({"type": "done"})

        def _emit(self, obj: dict):
            try:
                self.wfile.write(f"data: {json.dumps(obj)}\n\n".encode("utf-8"))
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass

    return Handler


def serve(app, host: str = "127.0.0.1", port: int = 7878) -> None:
    ui = QueueUI()
    app.agent.ui = ui  # route agent output to the web stream
    lock = threading.Lock()
    httpd = ThreadingHTTPServer((host, port), _make_handler(app, ui, lock))
    url = f"http://{host}:{port}"
    print(f"Onyx web UI on {url}  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping…")
    finally:
        httpd.server_close()
        app.shutdown()
