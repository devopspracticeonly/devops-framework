from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        bodies = {"/": "DevOps sample on " + os.getenv("HOSTNAME", "local"),
                  "/health": "Healthy",
                  "/metrics": "# TYPE demo_up gauge\ndemo_up 1\n"}
        body = bodies.get(self.path, "Not found").encode()
        self.send_response(200 if self.path in bodies else 404)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
