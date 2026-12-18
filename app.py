"""TMNZ Messenger V15 — same-origin WSGI web app with persistent private inbox."""
import os, json, re, secrets, time, hashlib, hmac, sqlite3, threading
from pathlib import Path
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlsplit
from collections import defaultdict, deque

ROOT=Path(__file__).resolve().parent
DATABASE_URL=os.environ.get('DATABASE_URL','')
DB_FILE=os.environ.get('TMNZ_DB_FILE',str(ROOT/'tmnz_local.sqlite3'))
PRODUCTION=os.environ.get('TMNZ_PRODUCTION','0')=='1'
if PRODUCTION and not DATABASE_URL:
    raise RuntimeError('Set DATABASE_URL to a persistent PostgreSQL database in production.')
if DATABASE_URL:
    import psycopg
    from psycopg.rows import dict_row
ASSETS={'e-'+k for k in ('joy','laugh','sad','cry','like','love','angry','wink','shock','cool','sleep','sorry','party','win')}|{'s-'+k for k in ('joy','laugh','like','love','sad','cry','win','party','cool','sorry')}
USER_RE=re.compile(r'^[a-z0-9_]{3,24}$')
SESSION_SECONDS=30*24*3600
lock=threading.Lock()
hits=defaultdict(deque)
ready=False
class APIError(Exception):
    def __init__(self,status,msg):self.status=status;self.msg=msg
class DB:
    def __enter__(self):
        if DATABASE_URL:self.conn=psycopg.connect(DATABASE_URL,row_factory=dict_row)
        else:
            self.conn=sqlite3.connect(DB_FILE,timeout=10)
            self.conn.row_factory=sqlite3.Row
            self.conn.execute('PRAGMA foreign_keys=ON')
        return self
    def __exit__(self,typ,val,tb):
        try:
            if typ:self.conn.rollback()
            else:self.conn.commit()
        finally:self.conn.close()
    def run(self,sql,params=()):
        return self.conn.execute(sql.replace('?', '%s') if DATABASE_URL else sql,params)
    def one(self,sql,params=()):
        r=self.run(sql,params).fetchone();return dict(r) if r else None
    def all(self,sql,params=()):return [dict(r) for r in self.run(sql,params).fetchall()]
def init():
    global ready
    if ready:return
    with lock:
        if ready:return
        auto='BIGSERIAL PRIMARY KEY' if DATABASE_URL else 'INTEGER PRIMARY KEY AUTOINCREMENT'
        with DB() as db:
            if DATABASE_URL:db.run('SELECT pg_advisory_xact_lock(151515)')
            for sql in [
                f'CREATE TABLE IF NOT EXISTS users (id {auto}, username TEXT NOT NULL UNIQUE, name TEXT NOT NULL, password TEXT NOT NULL, created BIGINT NOT NULL)',
                'CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires BIGINT NOT NULL)',
                'CREATE TABLE IF NOT EXISTS contacts (owner BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE, friend BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE, PRIMARY KEY(owner,friend))',
                f'CREATE TABLE IF NOT EXISTS messages (id {auto}, sender BIGINT NOT NULL REFERENCES users(id), recipient BIGINT NOT NULL REFERENCES users(id), kind TEXT NOT NULL, body TEXT NOT NULL, created BIGINT NOT NULL, read_at BIGINT)',
                'CREATE INDEX IF NOT EXISTS message_sender ON messages(sender,recipient,id)',
                'CREATE INDEX IF NOT EXISTS message_recipient ON messages(recipient,sender,id)',
                'CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires)']:
                db.run(sql)
        ready=True
def now():return int(time.time())
def password_hash(p,salt=None):
    salt=salt or secrets.token_hex(16)
    return salt+':'+hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1,dklen=32).hex()
def password_ok(p,stored):
    try:return hmac.compare_digest(password_hash(p,stored.split(':')[0]),stored)
    except (ValueError,TypeError):return False
def token_hash(t):return hashlib.sha256(t.encode()).hexdigest()
def get_cookie(env):
    try:
        c=SimpleCookie(env.get('HTTP_COOKIE',''));return c['tmnz_session'].value if 'tmnz_session' in c else ''
    except Exception:return ''
def cookie(value='',max_age=SESSION_SECONDS):
    return 'tmnz_session='+value+'; Path=/; HttpOnly; SameSite=Strict; Max-Age='+str(max_age)+('; Secure' if PRODUCTION else '')
def get_current(db,env):
    token=get_cookie(env)
    if not token or len(token)>100:return None
    return db.one('SELECT u.id,u.username,u.name FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>?',(token_hash(token),now()))
def require_user(db,env):
    u=get_current(db,env)
    if not u:raise APIError(401,'Inicia sesión nuevamente.')
    return u
def new_session(db,uid,env):
    old=get_cookie(env)
    if old:db.run('DELETE FROM sessions WHERE token_hash=?',(token_hash(old),))
    db.run('DELETE FROM sessions WHERE expires<?',(now(),))
    t=secrets.token_urlsafe(32)
    db.run('INSERT INTO sessions(token_hash,user_id,expires) VALUES (?,?,?)',(token_hash(t),uid,now()+SESSION_SECONDS))
    return cookie(t)
def rate(key,n,seconds):
    with lock:
        current=time.monotonic()
        if len(hits)>10000:
            for k,v in list(hits.items()):
                if not v or current-v[-1]>900:del hits[k]
            if len(hits)>20000:raise APIError(429,'Inténtalo más tarde.')
        d=hits[key]
        while d and current-d[0]>seconds:d.popleft()
        if len(d)>=n:raise APIError(429,'Demasiados intentos. Espera un momento.')
        d.append(current)
def ip(env):
    # Render terminates TLS; use last forwarded hop only when configured as production.
    return (env.get('HTTP_X_FORWARDED_FOR','').split(',')[-1].strip() if PRODUCTION else '') or env.get('REMOTE_ADDR','unknown')
def post_data(env):
    if env.get('HTTP_ORIGIN'):
        origin=urlsplit(env['HTTP_ORIGIN'])
        if origin.netloc.lower()!=env.get('HTTP_HOST','').lower() or origin.scheme not in ('http','https') or (PRODUCTION and origin.scheme!='https'):
            raise APIError(403,'Origen no autorizado.')
    if env.get('HTTP_SEC_FETCH_SITE')=='cross-site':raise APIError(403,'Origen no autorizado.')
    if not env.get('CONTENT_TYPE','').startswith('application/json'):raise APIError(415,'Formato no válido.')
    try:
        n=int(env.get('CONTENT_LENGTH') or 0)
        if n<1 or n>10000:raise ValueError()
        data=json.loads(env['wsgi.input'].read(n))
        if not isinstance(data,dict):raise ValueError()
        return data
    except (ValueError,UnicodeError):raise APIError(400,'Datos no válidos.')
def username(v):return v.strip().lower() if isinstance(v,str) else ''
def contact_target(db,v,me):
    u=db.one('SELECT id,username,name FROM users WHERE username=?',(username(v),))
    if not u or u['id']==me:raise APIError(404,'Usuario no encontrado.')
    return u
def allowed_chat(db,me,peer):
    return bool(db.one('SELECT owner FROM contacts WHERE owner=? AND friend=?',(me,peer)) or db.one('SELECT id FROM messages WHERE (sender=? AND recipient=?) OR (sender=? AND recipient=?) LIMIT 1',(me,peer,peer,me)))
def api(env,path,method):
    query=parse_qs(env.get('QUERY_STRING',''))
    q=lambda k,default='':query.get(k,[default])[0]
    d=post_data(env) if method=='POST' else {}
    with DB() as db:
        if path=='/api/me' and method=='GET':return {'user':get_current(db,env)},[]
        if path in ('/api/register','/api/login') and method=='POST':
            u=username(d.get('username'));p=d.get('password')
            if not USER_RE.fullmatch(u) or not isinstance(p,str) or not 1<=len(p)<=128:raise APIError(400,'Usuario o contraseña no válidos.')
            rate(('auth-ip',ip(env)),30,300)
            rate(('auth-user',u),8,300)
            if path.endswith('register'):
                name=d.get('name','')
                if not isinstance(name,str) or not 1<=len(name.strip())<=40 or not 10<=len(p)<=128:raise APIError(400,'Nombre válido y contraseña de al menos 10 caracteres.')
                result=db.one('INSERT INTO users(username,name,password,created) VALUES (?,?,?,?) ON CONFLICT(username) DO NOTHING RETURNING id,username,name',(u,name.strip(),password_hash(p),now()))
                if not result:raise APIError(409,'Ese usuario ya existe.')
            else:
                r=db.one('SELECT id,username,name,password FROM users WHERE username=?',(u,))
                # Keep the cost comparable for unknown users.
                valid=password_ok(p,r['password']) if r else password_ok(p,'0'*32+':'+'0'*64)
                if not r or not valid:raise APIError(401,'Usuario o contraseña incorrectos.')
                result={k:r[k] for k in ('id','username','name')}
            return {'user':result},[('Set-Cookie',new_session(db,result['id'],env))]
        if path=='/api/logout' and method=='POST':
            c=get_cookie(env)
            if c:db.run('DELETE FROM sessions WHERE token_hash=?',(token_hash(c),))
            return {'ok':True},[('Set-Cookie',cookie('',0))]
        me=require_user(db,env);uid=me['id']
        if path=='/api/contacts' and method=='POST':
            rate(('add',uid),30,60)
            peer=contact_target(db,d.get('username'),uid)
            db.run('INSERT INTO contacts(owner,friend) VALUES (?,?) ON CONFLICT(owner,friend) DO NOTHING',(uid,peer['id']))
            return {'contact':peer},[]
        if path=='/api/contacts' and method=='GET':
            rows=db.all('''SELECT u.username,u.name,
             (SELECT COUNT(*) FROM messages m WHERE m.sender=u.id AND m.recipient=? AND m.read_at IS NULL) AS unread,
             (SELECT MAX(m.id) FROM messages m WHERE (m.sender=u.id AND m.recipient=?) OR (m.sender=? AND m.recipient=u.id)) AS last_id
             FROM users u WHERE u.id IN (SELECT friend FROM contacts WHERE owner=? UNION SELECT sender FROM messages WHERE recipient=? UNION SELECT recipient FROM messages WHERE sender=?)
             ORDER BY CASE WHEN (SELECT MAX(m.id) FROM messages m WHERE (m.sender=u.id AND m.recipient=?) OR (m.sender=? AND m.recipient=u.id)) IS NULL THEN 1 ELSE 0 END,last_id DESC,u.username''',(uid,uid,uid,uid,uid,uid,uid,uid))
            return {'contacts':rows},[]
        if path=='/api/messages' and method=='GET':
            peer=contact_target(db,q('with'),uid)
            if not allowed_chat(db,uid,peer['id']):raise APIError(403,'Agrega este contacto primero.')
            try:before=int(q('before','0'));after=int(q('after','0'))
            except ValueError:raise APIError(400,'Página no válida.')
            if before<0 or after<0 or (before and after) or max(before,after)>=2**63:raise APIError(400,'Página no válida.')
            params=[uid,peer['id'],peer['id'],uid]
            sql='SELECT id,sender,recipient,kind,body,created,read_at FROM messages WHERE ((sender=? AND recipient=?) OR (sender=? AND recipient=?))'
            if before:sql+=' AND id<?';params.append(before)
            if after:sql+=' AND id>?';params.append(after)
            rows=db.all(sql+(' ORDER BY id ASC LIMIT 101' if after else ' ORDER BY id DESC LIMIT 101'),params)
            more=len(rows)>100;rows=rows[:100]
            if not after:rows.reverse()
            return {'messages':[{**m,'mine':m['sender']==uid} for m in rows],'more':more},[]
        if path=='/api/messages' and method=='POST':
            rate(('send',uid),50,60)
            peer=contact_target(db,d.get('with'),uid)
            if not allowed_chat(db,uid,peer['id']):raise APIError(403,'Agrega este contacto primero.')
            kind=d.get('kind');body=d.get('body')
            if not isinstance(body,str):raise APIError(400,'Mensaje inválido.')
            body=body.strip()
            if kind=='text' and 1<=len(body)<=1500 or kind=='asset' and body in ASSETS:
                m=db.one('INSERT INTO messages(sender,recipient,kind,body,created) VALUES (?,?,?,?,?) RETURNING id,sender,recipient,kind,body,created,read_at',(uid,peer['id'],kind,body,now()))
                return {'message':{**m,'mine':True}},[]
            raise APIError(400,'Mensaje inválido.')
        if path=='/api/read' and method=='POST':
            peer=contact_target(db,d.get('with'),uid);upto=d.get('upto')
            if type(upto)!=int or not 1<=upto<2**63:raise APIError(400,'Mensaje inválido.')
            db.run('UPDATE messages SET read_at=? WHERE recipient=? AND sender=? AND id<=? AND read_at IS NULL',(now(),uid,peer['id'],upto))
            return {'ok':True},[]
        raise APIError(404,'Ruta no encontrada.')
STATUS={200:'OK',400:'Bad Request',401:'Unauthorized',403:'Forbidden',404:'Not Found',405:'Method Not Allowed',409:'Conflict',415:'Unsupported Media Type',429:'Too Many Requests',500:'Internal Server Error'}
def application(env,start_response):
    path=env.get('PATH_INFO','/');method=env.get('REQUEST_METHOD','GET')
    headers=[('X-Content-Type-Options','nosniff'),('Referrer-Policy','no-referrer'),('X-Frame-Options','DENY'),('Cache-Control','no-store')]
    if PRODUCTION:headers.append(('Strict-Transport-Security','max-age=31536000'))
    if path in ('/','/index.html') and method=='GET':
        content=(ROOT/'index.html').read_bytes();start_response('200 OK',headers+[('Content-Type','text/html; charset=utf-8'),('Content-Length',str(len(content)))]);return [content]
    status=200
    try:
        if not path.startswith('/api/'):raise APIError(404,'Ruta no encontrada.')
        if method not in ('GET','POST'):raise APIError(405,'Método no permitido.')
        init();data,extra=api(env,path,method);headers.extend(extra)
    except APIError as ex:status=ex.status;data={'error':ex.msg}
    except Exception:
        import traceback;traceback.print_exc();status=500;data={'error':'No se pudo acceder al servidor. Inténtalo más tarde.'}
    content=json.dumps(data,ensure_ascii=False).encode()
    start_response(str(status)+' '+STATUS[status],headers+[('Content-Type','application/json; charset=utf-8'),('Content-Length',str(len(content)))])
    return [content]
if __name__=='__main__':
    from wsgiref.simple_server import make_server
    init()
    with make_server('127.0.0.1',int(os.getenv('PORT','8000')),application) as server:
        print('TMNZ local: http://127.0.0.1:8000')
        server.serve_forever()
