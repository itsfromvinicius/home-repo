import ssl, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
H="<!doctype html><meta charset=utf-8><style>body{margin:0;font-size:24px}input,button{display:block;width:500px;height:70px;font-size:24px}</style>"
LOGIN=H+"<title>LOGIN</title><form method=post action=/entrou><input name=e value=x><input id=p name=p type=password autofocus><button>Log in</button></form>"
HOME=H+"<title>HOME</title><h1>dentro</h1>"
INT=H+"<title>INTEG</title><h1>Pessoa Secreta</h1><p>outro app</p><p>canal-envio</p><p>Active</p>"
EXP=H+"""<title>EXPLORER</title><button onclick="this.textContent='canal-envio'" aria-label="Meta App">app</button><button>Get User Access Token</button><input id=t aria-label=token>
<button onclick="open('https://www.facebook.com/v25.0/dialog/oauth','c','width=520,height=600')">Generate Access Token</button><script>addEventListener('message',e=>t.value=e.data)</script>"""
CONS=H+"<title>CONSENT</title><p>canal-envio quer publicar</p><input type=password id=s autofocus aria-label=senha><button onclick=\"if(s.value==='abc'){opener.postMessage('EAA'+'x'.repeat(40),'*');window.close()}\">Continue</button>"
DEB=H+"<title>DEBUG</title><input id=d aria-label=token><button onclick='r.hidden=0'>Debug</button><div id=r hidden><p>App 1806 : canal-envio</p><p>pages_show_list, pages_read_engagement, pages_manage_posts, instagram_basic, instagram_manage_contents, public_profile</p><button onclick=\"l.textContent='EAA'+'L'.repeat(60)\">Extend Access Token</button><p id=l style='font-size:9px'></p></div>"
class R(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        h=self.headers.get('Host',''); p=self.path.split('?')[0]
        with open(sys.argv[3],'a') as f: f.write(f"GET {h}{p}\n")
        c=DEB if 'debug' in p else EXP if h.startswith('developers') else LOGIN if p.startswith('/login') or (h.endswith('tiktok.com') and 'sessao=1' not in self.headers.get('Cookie','')) else INT if p.startswith('/settings') else CONS if 'dialog' in p else HOME
        self.r(c)
    def r(self,c,cod=200,cookies=False,**k):
        b=c.encode(); self.send_response(cod); self.send_header('Content-Type','text/html'); self.send_header('Content-Length',str(len(b)))
        for a,v in k.items(): self.send_header(a.replace('_','-'),v)
        tk=self.headers.get('Host','').endswith('tiktok.com')
        for n in (('sessao',) if tk else ('c_user','xs')) if cookies else (): self.send_header('Set-Cookie',n+'=1; Domain='+('.tiktok.com' if tk else '.facebook.com')+'; Path=/; Max-Age=999999; Secure')
        self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        b=self.rfile.read(int(self.headers['Content-Length'])).decode(errors='replace')
        ok='p=abc' in b
        with open(sys.argv[3],'a') as f: f.write(f"POST senha certa={ok}\n")
        self.r('',303,Location='/' if ok else '/login/',cookies=ok)
s=ThreadingHTTPServer(('127.0.0.1',int(sys.argv[1])),R)
c=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain(sys.argv[2])
s.socket=c.wrap_socket(s.socket,server_side=True); s.serve_forever()
