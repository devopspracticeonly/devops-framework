import hashlib, hmac, json, os, re, secrets, time, logging
from datetime import datetime, timezone, timedelta
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log=logging.getLogger("secureboard")
ROUNDS=600_000
SESSION_SECONDS=8*3600
USER_RE=re.compile(r"[a-z0-9][a-z0-9_.-]{2,31}\Z")
COOKIE="secureboard_session"
SECURE=os.getenv("COOKIE_SECURE","false").lower()=="true"
REGISTER=os.getenv("ALLOW_REGISTRATION","true").lower()=="true"
DUMMY_SALT=bytes(16)

def hash_password(password,salt=None):
    salt=secrets.token_bytes(16) if salt is None else salt
    return salt,hashlib.pbkdf2_hmac("sha256",password.encode("utf-8"),salt,ROUNDS)

def matches(password,salt,digest):
    return hmac.compare_digest(hash_password(password,bytes(salt))[1],bytes(digest))

def token_hash(token): return hashlib.sha256(token.encode("ascii")).hexdigest()

class Store:
    def connect(self):
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(host=os.environ.get("DB_HOST","secureboard-db"),
          dbname=os.environ["POSTGRES_DB"],user=os.environ["POSTGRES_USER"],
          password=os.environ["POSTGRES_PASSWORD"],connect_timeout=3,row_factory=dict_row)
    def init(self):
        with self.connect() as c:
            c.execute("SELECT pg_advisory_xact_lock(837126)")
            c.execute("""CREATE TABLE IF NOT EXISTS users (
              id BIGSERIAL PRIMARY KEY, username VARCHAR(32) UNIQUE NOT NULL,
              salt BYTEA NOT NULL, password_hash BYTEA NOT NULL, failures INTEGER NOT NULL DEFAULT 0,
              locked_until TIMESTAMPTZ)""")
            c.execute("""CREATE TABLE IF NOT EXISTS sessions (
              token_hash CHAR(64) PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              expires_at TIMESTAMPTZ NOT NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS tasks (
              id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              title VARCHAR(160) NOT NULL, priority VARCHAR(10) NOT NULL CHECK(priority IN ('low','normal','high')),
              done BOOLEAN NOT NULL DEFAULT FALSE)""")
    def health(self):
        with self.connect() as c: c.execute("SELECT 1").fetchone()
    def register(self,username,password):
        salt,digest=hash_password(password)
        with self.connect() as c:
            return c.execute("INSERT INTO users(username,salt,password_hash) VALUES (%s,%s,%s) ON CONFLICT(username) DO NOTHING RETURNING id,username",(username,salt,digest)).fetchone()
    def login(self,username,password):
        now=datetime.now(timezone.utc)
        with self.connect() as c:
            user=c.execute("SELECT * FROM users WHERE username=%s FOR UPDATE",(username,)).fetchone()
            if not user:
                hash_password(password,DUMMY_SALT);return None
            if user["locked_until"] and user["locked_until"]>now:
                return None
            failures=0 if user["locked_until"] else user["failures"]
            if not matches(password,user["salt"],user["password_hash"]):
                failures+=1
                c.execute("UPDATE users SET failures=%s,locked_until=%s WHERE id=%s",(failures,now+timedelta(minutes=10) if failures>=5 else None,user["id"]))
                return None
            c.execute("UPDATE users SET failures=0,locked_until=NULL WHERE id=%s",(user["id"],))
            c.execute("DELETE FROM sessions WHERE expires_at<=now()")
            token=secrets.token_urlsafe(32)
            c.execute("INSERT INTO sessions(token_hash,user_id,expires_at) VALUES (%s,%s,%s)",(token_hash(token),user["id"],now+timedelta(seconds=SESSION_SECONDS)))
            return {"id":user["id"],"username":user["username"]},token
    def session(self,token):
        with self.connect() as c:
            return c.execute("SELECT u.id,u.username FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=%s AND s.expires_at>now()",(token_hash(token),)).fetchone()
    def logout(self,token):
        with self.connect() as c:c.execute("DELETE FROM sessions WHERE token_hash=%s",(token_hash(token),))
    def tasks(self,user_id):
        with self.connect() as c:return c.execute("SELECT id,title,priority,done FROM tasks WHERE user_id=%s ORDER BY id DESC",(user_id,)).fetchall()
    def create(self,user_id,title,priority):
        with self.connect() as c:return c.execute("INSERT INTO tasks(user_id,title,priority) VALUES (%s,%s,%s) RETURNING id,title,priority,done",(user_id,title,priority)).fetchone()
    def update(self,user_id,task_id,done):
        with self.connect() as c:return c.execute("UPDATE tasks SET done=%s WHERE user_id=%s AND id=%s RETURNING id,title,priority,done",(done,user_id,task_id)).fetchone()
    def delete(self,user_id,task_id):
        with self.connect() as c:return c.execute("DELETE FROM tasks WHERE user_id=%s AND id=%s RETURNING id",(user_id,task_id)).fetchone()
    def delete_account(self,user_id,password):
        with self.connect() as c:
            user=c.execute("SELECT salt,password_hash FROM users WHERE id=%s FOR UPDATE",(user_id,)).fetchone()
            if not user or not matches(password,user["salt"],user["password_hash"]):return False
            c.execute("DELETE FROM users WHERE id=%s",(user_id,));return True

class BadRequest(Exception):pass
class Handler(BaseHTTPRequestHandler):
    store=Store()
    def reply(self,status,body=None,cookie=None):
        content=b"" if body is None else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        if cookie:self.send_header("Set-Cookie",cookie)
        self.send_header("Content-Length",str(len(content)));self.end_headers()
        if content:self.wfile.write(content)
    def cookie(self,token="",expire=False):
        return f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={0 if expire else SESSION_SECONDS}"+("; Secure" if SECURE else "")
    def token(self):
        try:
            c=SimpleCookie();c.load(self.headers.get("Cookie",""));v=c.get(COOKIE)
            return v.value if v and re.fullmatch(r"[A-Za-z0-9_-]{43}",v.value) else None
        except CookieError:return None
    def data(self):
        try:
            if self.headers.get_content_type()!="application/json":raise BadRequest("JSON required")
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=4096:raise BadRequest("Invalid request size")
            value=json.loads(self.rfile.read(length))
            if not isinstance(value,dict):raise BadRequest("Expected JSON object")
            return value
        except (ValueError,UnicodeError):raise BadRequest("Invalid JSON")
    def credentials(self,register=False):
        data=self.data();u=data.get("username");p=data.get("password")
        if not isinstance(u,str) or not isinstance(p,str):raise BadRequest("User ID and password required")
        u=u.strip().lower()
        if not USER_RE.fullmatch(u) or not (12 if register else 1)<=len(p)<=128:raise BadRequest("User ID: 3–32 letters, digits, . _ -; password: 12–128 characters for registration")
        return u,p
    def dispatch(self,method):
        try:
            path=self.path.split("?",1)[0]
            if method=="GET" and path=="/live":return self.reply(200,{"status":"ok"})
            if method=="GET" and path=="/api/health":
                self.store.health();return self.reply(200,{"status":"ok","database":"connected"})
            # CSRF defense: require a non-simple request header for all mutations;
            # no CORS responses are emitted. SameSite=Strict adds protection.
            if method!="GET" and self.headers.get("X-Secureboard-Request")!="1":
                return self.reply(403,{"error":"Request header required"})
            if method=="POST" and path=="/api/register":
                if not REGISTER:return self.reply(403,{"error":"Registration disabled"})
                u,p=self.credentials(True)
                user=self.store.register(u,p)
                return self.reply(201,user) if user else self.reply(409,{"error":"User ID is unavailable"})
            if method=="POST" and path=="/api/login":
                u,p=self.credentials()
                result=self.store.login(u,p)
                if not result:return self.reply(401,{"error":"Invalid credentials or temporarily locked account"})
                user,token=result
                old=self.token()
                if old:self.store.logout(old)
                return self.reply(200,user,self.cookie(token))
            token=self.token()
            user=self.store.session(token) if token else None
            if not user:return self.reply(401,{"error":"Please sign in"})
            uid=user["id"]
            if method=="POST" and path=="/api/logout":
                self.store.logout(token);return self.reply(204,cookie=self.cookie(expire=True))
            if method=="GET" and path=="/api/me":return self.reply(200,user)
            if method=="DELETE" and path=="/api/account":
                password=self.data().get("password")
                if not isinstance(password,str) or not 1<=len(password)<=128:raise BadRequest("Password required")
                if not self.store.delete_account(uid,password):return self.reply(403,{"error":"Password verification failed"})
                return self.reply(204,cookie=self.cookie(expire=True))
            if method=="GET" and path=="/api/tasks":return self.reply(200,self.store.tasks(uid))
            if method=="POST" and path=="/api/tasks":
                d=self.data();title=d.get("title");priority=d.get("priority","normal")
                if not isinstance(title,str) or not 1<=len(title.strip())<=160:raise BadRequest("Task title must be 1–160 characters")
                if priority not in ("low","normal","high"):raise BadRequest("Invalid priority")
                return self.reply(201,self.store.create(uid,title.strip(),priority))
            m=re.fullmatch(r"/api/tasks/([1-9][0-9]{0,17})",path)
            if m and method=="PATCH":
                done=self.data().get("done")
                if not isinstance(done,bool):raise BadRequest("done must be boolean")
                result=self.store.update(uid,int(m[1]),done)
                return self.reply(200,result) if result else self.reply(404,{"error":"Task not found"})
            if m and method=="DELETE":
                result=self.store.delete(uid,int(m[1]))
                return self.reply(204) if result else self.reply(404,{"error":"Task not found"})
            self.reply(404,{"error":"Not found"})
        except BadRequest as e:self.reply(400,{"error":str(e)})
        except Exception:
            log.exception("Request failed");self.reply(503,{"error":"Service temporarily unavailable"})
    def do_GET(self):self.dispatch("GET")
    def do_POST(self):self.dispatch("POST")
    def do_PATCH(self):self.dispatch("PATCH")
    def do_DELETE(self):self.dispatch("DELETE")
if __name__=="__main__":
    logging.basicConfig(level=logging.INFO)
    for attempt in range(60):
        try:Handler.store.init();break
        except Exception:log.warning("Waiting for database (%s/60)",attempt+1);time.sleep(2)
    else:raise SystemExit("Database initialization failed")
    ThreadingHTTPServer(("0.0.0.0",8080),Handler).serve_forever()
