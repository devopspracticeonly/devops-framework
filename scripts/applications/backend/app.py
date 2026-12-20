import json, os, re, time, logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger("taskboard")

class Store:
    def connect(self):
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(host=os.environ.get("DB_HOST", "taskboard-db"),
            dbname=os.environ["POSTGRES_DB"], user=os.environ["POSTGRES_USER"],
            password=os.environ["POSTGRES_PASSWORD"], connect_timeout=3, row_factory=dict_row)
    def init(self):
        with self.connect() as c:
            c.execute("SELECT pg_advisory_xact_lock(837125)")
            c.execute("CREATE TABLE IF NOT EXISTS tasks (id BIGSERIAL PRIMARY KEY, title VARCHAR(160) NOT NULL, done BOOLEAN NOT NULL DEFAULT FALSE)")
    def health(self):
        with self.connect() as c: c.execute("SELECT 1").fetchone()
    def list(self):
        with self.connect() as c: return c.execute("SELECT id,title,done FROM tasks ORDER BY id DESC").fetchall()
    def create(self, title):
        with self.connect() as c: return c.execute("INSERT INTO tasks(title) VALUES (%s) RETURNING id,title,done",(title,)).fetchone()
    def update(self, task_id, done):
        with self.connect() as c: return c.execute("UPDATE tasks SET done=%s WHERE id=%s RETURNING id,title,done",(done,task_id)).fetchone()
    def delete(self, task_id):
        with self.connect() as c: return c.execute("DELETE FROM tasks WHERE id=%s RETURNING id",(task_id,)).fetchone()

class BadRequest(Exception): pass

class Handler(BaseHTTPRequestHandler):
    store = Store()
    def reply(self, status, body=None):
        content = b"" if body is None else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(content)))
        self.end_headers()
        if content: self.wfile.write(content)
    def payload(self):
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 0 < size <= 4096: raise BadRequest("Invalid request size")
            value=json.loads(self.rfile.read(size))
            if not isinstance(value,dict): raise BadRequest("Expected a JSON object")
            return value
        except (ValueError,UnicodeError): raise BadRequest("Invalid JSON")
    def dispatch(self, method):
        try:
            path=self.path.split("?",1)[0]
            if method=="GET" and path=="/live": return self.reply(200,{"status":"ok"})
            if method=="GET" and path=="/api/health":
                self.store.health(); return self.reply(200,{"status":"ok","database":"connected"})
            if method=="GET" and path=="/api/tasks": return self.reply(200,self.store.list())
            if method=="POST" and path=="/api/tasks":
                title=self.payload().get("title")
                if not isinstance(title,str) or not 1<=len(title.strip())<=160: raise BadRequest("Title must contain 1–160 characters")
                return self.reply(201,self.store.create(title.strip()))
            match=re.fullmatch(r"/api/tasks/([1-9][0-9]{0,17})",path)
            if match and method=="PATCH":
                done=self.payload().get("done")
                if not isinstance(done,bool): raise BadRequest("done must be a boolean")
                result=self.store.update(int(match[1]),done)
                return self.reply(200,result) if result else self.reply(404,{"error":"Task not found"})
            if match and method=="DELETE":
                result=self.store.delete(int(match[1]))
                return self.reply(204) if result else self.reply(404,{"error":"Task not found"})
            self.reply(404,{"error":"Not found"})
        except BadRequest as e: self.reply(400,{"error":str(e)})
        except Exception:
            log.exception("API request failed")
            self.reply(503,{"error":"Database or service unavailable"})
    def do_GET(self): self.dispatch("GET")
    def do_POST(self): self.dispatch("POST")
    def do_PATCH(self): self.dispatch("PATCH")
    def do_DELETE(self): self.dispatch("DELETE")

if __name__=="__main__":
    logging.basicConfig(level=logging.INFO)
    for attempt in range(60):
        try: Handler.store.init(); break
        except Exception:
            log.warning("Waiting for database (%d/60)",attempt+1); time.sleep(2)
    else: raise SystemExit("Database initialization failed")
    ThreadingHTTPServer(("0.0.0.0",8080),Handler).serve_forever()
