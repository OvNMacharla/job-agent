#!/usr/bin/env python3
"""
JobFlow Agent Server  —  MongoDB edition
Run: python jobflow_server.py
Dashboard: http://localhost:8765
"""
import http.server, json, os, sys, threading, webbrowser, subprocess

PORT      = 8765
BASE_DIR  = os.path.dirname(os.path.abspath(__file__))
HTML_FILE = os.path.join(BASE_DIR, 'JobFlow_Dashboard.html')
RESUME_DIR= os.path.join(BASE_DIR, 'uploads')
os.makedirs(RESUME_DIR, exist_ok=True)

_agent_process = None
_agent_lock    = threading.Lock()

# ── DB import (with graceful fallback) ────────────────────────────────────────
try:
    import db as _db
    DB_OK = _db.is_connected()
except Exception as _e:
    print(f"  ️  MongoDB not available: {_e}")
    DB_OK = False

# ── Agent control ─────────────────────────────────────────────────────────────

def agent_is_running():
    global _agent_process
    with _agent_lock:
        if _agent_process is None: return False
        if _agent_process.poll() is None: return True
        _agent_process = None
        return False

def agent_pid():
    global _agent_process
    with _agent_lock:
        if _agent_process and _agent_process.poll() is None:
            return _agent_process.pid
    return None

def start_agent():
    global _agent_process
    if agent_is_running():
        return {'ok': False, 'error': 'Already running', 'pid': agent_pid()}

    if not DB_OK:
        return {'ok': False, 'error': 'MongoDB not connected'}

    main_path = os.path.join(BASE_DIR, 'main.py')
    if not os.path.exists(main_path):
        return {'ok': False, 'error': 'main.py not found'}

    cfg = _db.load_config()
    missing = []
    if not cfg.get('enabled_platforms'): missing.append('platform')
    if not cfg.get('anthropic_api_key'): missing.append('API key')
    if not cfg.get('resume_path') or not os.path.exists(cfg.get('resume_path','')): missing.append('resume')
    if missing:
        return {'ok': False, 'error': 'Missing: ' + ', '.join(missing)}

    # Write .env
    lines = [
        'ANTHROPIC_API_KEY=' + cfg.get('anthropic_api_key',''),
        'MONGO_URI='         + cfg.get('mongo_uri',''),
        'LINKEDIN_EMAIL='    + cfg.get('linkedin_email',''),
        'LINKEDIN_PASSWORD=' + cfg.get('linkedin_password',''),
        'NAUKRI_EMAIL='      + cfg.get('naukri_email',''),
        'NAUKRI_PASSWORD='   + cfg.get('naukri_password',''),
        'HIRIST_EMAIL='      + cfg.get('hirist_email',''),
        'HIRIST_PASSWORD='   + cfg.get('hirist_password',''),
    ]
    with open(os.path.join(BASE_DIR, '.env'), 'w') as f:
        f.write('\n'.join(lines))

    try:
        proc = subprocess.Popen(
            [sys.executable, main_path], cwd=BASE_DIR,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1)
        with _agent_lock:
            _agent_process = proc
        def _stream():
            for line in proc.stdout:
                print('[AGENT] ' + line, end='', flush=True)
            print('[AGENT] Done.')
        threading.Thread(target=_stream, daemon=True).start()
        print('Agent PID=%d' % proc.pid)
        return {'ok': True, 'pid': proc.pid}
    except Exception as e:
        return {'ok': False, 'error': str(e)}

def stop_agent():
    global _agent_process
    with _agent_lock:
        if _agent_process and _agent_process.poll() is None:
            _agent_process.terminate()
            _agent_process = None
            return {'ok': True, 'message': 'Agent stopped'}
    return {'ok': False, 'message': 'Not running'}

# ── HTTP handler ──────────────────────────────────────────────────────────────

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def cors(self):
        self.send_header('Access-Control-Allow-Origin','*')
        self.send_header('Access-Control-Allow-Methods','GET,POST,OPTIONS')
        self.send_header('Access-Control-Allow-Headers','Content-Type,X-Filename')

    def json(self, code, data):
        body = json.dumps(data, ensure_ascii=False, default=str).encode()
        self.send_response(code)
        self.send_header('Content-Type','application/json')
        self.cors()
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(200); self.cors(); self.end_headers()

    def do_GET(self):
        p = self.path.split('?')[0]

        if p in ('/','/index.html'):
            if not os.path.exists(HTML_FILE):
                self.send_error(404,'Dashboard not found'); return
            with open(HTML_FILE,'rb') as f: body=f.read()
            self.send_response(200)
            self.send_header('Content-Type','text/html; charset=utf-8')
            self.cors(); self.end_headers(); self.wfile.write(body)

        elif p == '/api/db/status':
            self.json(200, {'connected': DB_OK})


        elif p == '/api/applications':

            try:

                from urllib.parse import urlparse, parse_qs

                qs = parse_qs(urlparse(self.path).query)

                status = qs.get('status', ['all'])[0]

                source = qs.get('source', ['all'])[0]

                search = qs.get('q', [''])[0]

                try:

                    skip = int(qs.get('skip', ['0'])[0])

                except:

                    skip = 0

                try:

                    limit = int(qs.get('limit', ['50'])[0])

                except:

                    limit = 50

                apps = _db.get_all_applications(

                    limit=limit,

                    skip=skip,

                    status=status if status != 'all' else None,

                    source=source if source != 'all' else None,

                    search=search or None

                )

                stats = _db.get_stats()

                # SAFETY FIX

                if apps is None:
                    apps = []

                if stats is None:
                    stats = {}

                self.json(200, {

                    'success': True,

                    'applications': apps,

                    'stats': stats

                })


            except Exception as e:

                print('ERROR /api/applications:', e)

                self.json(500, {

                    'success': False,

                    'applications': [],

                    'stats': {},

                    'error': str(e)

                })
        elif p == '/api/stats':
            self.json(200, _db.get_stats())

        elif p == '/api/agent/status':
            self.json(200, {'running': agent_is_running(), 'pid': agent_pid()})

        elif p == '/api/config':
            cfg  = _db.load_config() if DB_OK else {}
            hide = {'linkedin_password','naukri_password','hirist_password','anthropic_api_key'}
            safe = {k: ('••••••••' if k in hide else v) for k,v in cfg.items()}
            rp   = cfg.get('resume_path','')
            safe['resume_info'] = {
                'uploaded': bool(rp and os.path.exists(rp)),
                'name': os.path.basename(rp) if rp else '',
                'size': os.path.getsize(rp) if rp and os.path.exists(rp) else 0,
            }
            self.json(200, safe)

        elif p == '/api/seen/count':
            self.json(200, {'count': _db.count_seen_urls() if DB_OK else 0})

        elif p == '/api/resumes/generated':
            from resume_engine import list_generated_resumes
            self.json(200, {'resumes': list_generated_resumes()})

        elif p == '/api/ats/stats':
            self.json(200, _db.get_ats_stats() if DB_OK else {})

        elif p.startswith('/api/resume/download/'):
            # Serve a generated resume file for download
            from resume_engine import get_resume_path
            filename = p.replace('/api/resume/download/', '').strip('/')
            filepath = get_resume_path(filename)
            if not filepath or not os.path.exists(filepath):
                self.send_error(404, 'Resume not found')
                return
            ext = os.path.splitext(filepath)[1].lower()
            ctype = 'application/pdf' if ext == '.pdf' else 'text/plain'
            with open(filepath, 'rb') as f:
                data = f.read()
            self.send_response(200)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Disposition',
                             f'attachment; filename="{filename}"')
            self.send_header('Content-Length', len(data))
            self.cors()
            self.end_headers()
            self.wfile.write(data)

        else:
            self.send_error(404)

    def do_POST(self):
        p = self.path

        # Resume upload
        if p == '/api/resume/upload':
            try:
                fname  = self.headers.get('X-Filename','resume.pdf')
                length = int(self.headers.get('Content-Length',0))
                safe   = os.path.basename(fname).replace(' ','_') or 'resume.pdf'
                dest   = os.path.join(RESUME_DIR, safe)
                with open(dest,'wb') as f:
                    f.write(self.rfile.read(length))
                if DB_OK:
                    cfg = _db.load_config()
                    cfg['resume_path'] = dest
                    _db.save_config(cfg)
                size = os.path.getsize(dest)
                print(f'Resume: {safe} ({size}B)')
                self.json(200,{'ok':True,'name':safe,'path':dest,'size':size})
            except Exception as e:
                self.json(500,{'ok':False,'error':str(e)})
            return

        # JSON body endpoints
        length = int(self.headers.get('Content-Length',0))
        raw    = self.rfile.read(length)
        try:
            body = json.loads(raw.decode()) if raw else {}
        except:
            self.json(400,{'ok':False,'error':'Bad JSON'}); return

        if p == '/api/config/save':
            try:
                if DB_OK:
                    existing = _db.load_config()
                    if 'resume_path' not in body and 'resume_path' in existing:
                        body['resume_path'] = existing['resume_path']
                    _db.save_config(body)
                self.json(200,{'ok':True})
            except Exception as e:
                self.json(500,{'ok':False,'error':str(e)})

        elif p == '/api/agent/start':
            self.json(200, start_agent())

        elif p == '/api/agent/stop':
            self.json(200, stop_agent())

        elif p == '/api/log/clear':
            if DB_OK: _db.clear_all_applications()
            self.json(200,{'ok':True})

        elif p == '/api/seen/clear':
            if DB_OK: _db.clear_seen_urls()
            self.json(200,{'ok':True,'message':'Seen jobs cleared'})

        elif p == '/api/application/delete':
            url = body.get('url','')
            ok  = _db.delete_application(url) if DB_OK else False
            self.json(200,{'ok':ok})

        elif p == '/api/application/mark':
            url    = body.get('url','')
            status = body.get('status','applied')
            ok     = _db.update_application_status(url, status) if DB_OK else False
            self.json(200,{'ok':ok})

        elif p == '/api/resume/delete':
            try:
                if DB_OK:
                    cfg = _db.load_config()
                    rp  = cfg.get('resume_path','')
                    if rp and os.path.exists(rp): os.remove(rp)
                    cfg['resume_path'] = ''
                    _db.save_config(cfg)
                self.json(200,{'ok':True})
            except Exception as e:
                self.json(500,{'ok':False,'error':str(e)})

        else:
            self.send_error(404)

def main():
    if not os.path.exists(HTML_FILE):
        print('ERROR: JobFlow_Dashboard.html not found in', BASE_DIR); sys.exit(1)
    stats = _db.get_stats() if DB_OK else {}
    print(f"""
  ╔══════════════════════════════════════════════╗
  ║       JobFlow Agent Dashboard (MongoDB)      ║
  ╠══════════════════════════════════════════════╣
  ║  Dashboard → http://localhost:{stats}             ║
  ║  MongoDB   → {' Connected' if DB_OK else ' NOT CONNECTED — check MONGO_URI':<22} ║
  ╠══════════════════════════════════════════════╣
  ║  Total     : {stats.get('total',0):<29} ║
  ║  Applied   : {stats.get('applied',0):<29} ║
  ║  Seen      : {stats.get('seen_total',0):<29} ║
  ╚══════════════════════════════════════════════╝
""")
    webbrowser.open(f'http://localhost:{PORT}')
    server = http.server.HTTPServer(('localhost',PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nStopped.\n')

if __name__ == '__main__':
    main()