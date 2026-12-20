import sys, hashlib, hmac, json, os, re, secrets, time, logging
from datetime import datetime, timezone, timedelta
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log=logging.getLogger("college")
ROUNDS=600_000
SESSION_SECONDS=8*3600
USER_RE=re.compile(r"[A-Z0-9][A-Z0-9-]{2,31}\Z")
COOKIE="college_session"
SECURE=os.getenv("COOKIE_SECURE","false").lower()=="true"
from demo_data import STUDENTS, results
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
        return psycopg.connect(host=os.environ.get("DB_HOST","college-db"),
          dbname=os.environ["POSTGRES_DB"],user=os.environ["POSTGRES_USER"],
          password=os.environ["POSTGRES_PASSWORD"],connect_timeout=3,row_factory=dict_row)
    def init(self):
        with self.connect() as c:
            c.execute("SELECT pg_advisory_xact_lock(837126)")
            c.execute("""CREATE TABLE IF NOT EXISTS users (
              id BIGSERIAL PRIMARY KEY, username VARCHAR(32) UNIQUE NOT NULL, name TEXT NOT NULL, program TEXT NOT NULL, year INTEGER NOT NULL, semester INTEGER NOT NULL, section TEXT NOT NULL,
              salt BYTEA NOT NULL, password_hash BYTEA NOT NULL, failures INTEGER NOT NULL DEFAULT 0,
              locked_until TIMESTAMPTZ)""")
            c.execute("""CREATE TABLE IF NOT EXISTS sessions (
              token_hash CHAR(64) PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              expires_at TIMESTAMPTZ NOT NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS marks (
              user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              semester INTEGER NOT NULL, code VARCHAR(16) NOT NULL, subject TEXT NOT NULL,
              internal INTEGER NOT NULL CHECK(internal BETWEEN 0 AND 30),
              external INTEGER NOT NULL CHECK(external BETWEEN 0 AND 70),
              attended INTEGER NOT NULL CHECK(attended >=0), classes INTEGER NOT NULL CHECK(classes>0 AND attended<=classes),
              PRIMARY KEY(user_id,semester,code))""")
    def health(self):
        with self.connect() as c: c.execute("SELECT 1").fetchone()
    def seed(self, credentials):
        expected={x["roll"] for x in STUDENTS}
        if set(credentials)!=expected:raise ValueError("Unexpected demo student set")
        with self.connect() as c:
            c.execute("SELECT pg_advisory_xact_lock(837126)")
            for s in STUDENTS:
                roll=s["roll"];password=credentials[roll]
                if not isinstance(password,str) or not 12<=len(password)<=128:raise ValueError("Invalid demo password")
                existing=c.execute("SELECT id,salt,password_hash FROM users WHERE username=%s FOR UPDATE",(roll,)).fetchone()
                if existing:
                    if not matches(password,existing["salt"],existing["password_hash"]):raise ValueError("Existing student credentials differ; restore previous local credential file")
                    continue
                salt,digest=hash_password(password)
                user=c.execute("INSERT INTO users(username,name,program,year,semester,section,salt,password_hash) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                    (roll,s["name"],s["program"],s["year"],s["semester"],s["section"],salt,digest)).fetchone()
                for row in results(s["variant"]):
                    c.execute("INSERT INTO marks(user_id,semester,code,subject,internal,external,attended,classes) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",(user["id"],*row))
    def seeded(self):
        with self.connect() as c:return c.execute("SELECT count(*) AS n FROM users").fetchone()["n"]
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
    def profile(self,user_id):
        with self.connect() as c:return c.execute("SELECT username AS roll,name,program,year,semester,section FROM users WHERE id=%s",(user_id,)).fetchone()
    def marks(self,user_id):
        with self.connect() as c:return c.execute("SELECT semester,code,subject,internal,external,attended,classes FROM marks WHERE user_id=%s ORDER BY semester,code",(user_id,)).fetchall()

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
        data=self.data();u=data.get("roll");p=data.get("password")
        if not isinstance(u,str) or not isinstance(p,str):raise BadRequest("Roll number and password required")
        u=u.strip().upper()
        if not USER_RE.fullmatch(u) or not (1)<=len(p)<=128:raise BadRequest("Enter a valid roll number and password")
        return u,p
    def dispatch(self,method):
        try:
            path=self.path.split("?",1)[0]
            if method=="GET" and path=="/live":return self.reply(200,{"status":"ok"})
            if method=="GET" and path=="/api/health":
                self.store.health();return self.reply(200,{"status":"ok","database":"connected"})
            # CSRF defense: require a non-simple request header for all mutations;
            # no CORS responses are emitted. SameSite=Strict adds protection.
            if method!="GET" and self.headers.get("X-College-Request")!="1":
                return self.reply(403,{"error":"Request header required"})
            if method=="POST" and path=="/api/login":
                u,p=self.credentials()
                result=self.store.login(u,p)
                if not result:return self.reply(401,{"error":"Invalid credentials or temporarily locked account"})
                user,token=result
                old=self.token()
                if old:self.store.logout(old)
                return self.reply(200,{"roll":user["username"]},self.cookie(token))
            token=self.token()
            user=self.store.session(token) if token else None
            if not user:return self.reply(401,{"error":"Please sign in"})
            uid=user["id"]
            if method=="POST" and path=="/api/logout":
                self.store.logout(token);return self.reply(204,cookie=self.cookie(expire=True))
            if method=="GET" and path=="/api/me":return self.reply(200,self.store.profile(uid))
            if method=="GET" and path=="/api/results":return self.reply(200,self.store.marks(uid))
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
    if len(sys.argv)>1:
        if sys.argv[1]=="seed":
            Handler.store.seed(json.load(sys.stdin));print("Demo records seeded/verified");sys.exit(0)
        if sys.argv[1]=="seed-status":
            print(Handler.store.seeded());sys.exit(0)
        raise SystemExit("Unknown administrative command")
    for attempt in range(60):
        try:Handler.store.init();break
        except Exception:log.warning("Waiting for database (%s/60)",attempt+1);time.sleep(2)
    else:raise SystemExit("Database initialization failed")
    ThreadingHTTPServer(("0.0.0.0",8080),Handler).serve_forever()
