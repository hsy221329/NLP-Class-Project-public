"""Loopback only. No dynamic file serving or admin route."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import sys
from urllib.parse import urlsplit

from .common import LIBRARY, ROOT, Invalid, compact, unique_keys
from .store import Conflict


class LocalServer(ThreadingHTTPServer):
    daemon_threads=False
    request_queue_size=64
    allow_reuse_address=False

    def __init__(self, port, store):
        self.store=store
        self.run_id=secrets.token_hex(16)  # public launch identifier, never a seat ticket
        super().__init__(("127.0.0.1",port), Handler)
        self.origin=f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    server_version="Table/3"
    sys_version=""

    def log_message(self,*args,**kwargs):
        # No request lines, headers, or tokens in the terminal.
        pass

    def send_data(self,data,kind="application/json; charset=utf-8",status=200):
        if not isinstance(data,bytes):
            data=compact(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        if self.path in ("/api/info","/api/ready"):
            self.send_header("X-Table-Run",self.server.run_id)
        self.send_header("Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; "
            "base-uri 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'none'")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (ConnectionAbortedError,ConnectionResetError,BrokenPipeError):
            # Closing a tab can cancel a large page image mid-response.
            self.close_connection=True

    def check_local(self):
        authority=self.server.origin.split("//",1)[1]
        return (self.headers.get("Host")==authority and
                self.headers.get("Origin",self.server.origin)==self.server.origin and
                self.headers.get("Sec-Fetch-Site","none") in ("none","same-origin"))

    def do_GET(self):
        # A browser extension or a link can start a cross-site navigation.
        # Only serve the public HTML shell to such a top-level visit. Never
        # grant this exception to API calls, embedded pages or POST.
        landing = (self.path in ("/", "/index.html") and
                   self.headers.get_all("Host")==[self.server.origin.split("//",1)[1]] and
                   "Origin" not in self.headers and
                   self.headers.get("Sec-Fetch-Mode")=="navigate" and
                   self.headers.get("Sec-Fetch-Dest")=="document")
        if not landing and not self.check_local():
            return self.send_data({"error":"仅限本机访问。"},status=403)
        path=urlsplit(self.path).path
        if path=="/api/ready" and getattr(self.server.store,"group",None):
            return self.send_data({"service_id":self.server.store.group["service_id"]})
        if path=="/api/info":
            return self.send_data(self.server.store.info())
        if path=="/":
            path="/index.html"
        if re.fullmatch(r"/(?:assets/)?[a-zA-Z0-9_-]+\.(?:html|js|css|svg|webp|png|ico|woff2)",path):
            # Published lobby art only. Original pages still require a seat and /api/page.
            web = (LIBRARY if path.startswith("/assets/") else ROOT) / "web"
            file = web / path.lstrip("/")
            if path=="/assets/eye.svg" and not file.is_file():
                web=ROOT/"web"
                file=web/"sample.svg"
            if file.is_file() and not file.is_symlink() and web.resolve() in file.resolve().parents:
                mime={".js":"text/javascript",".html":"text/html",".css":"text/css",
                      ".svg":"image/svg+xml",".webp":"image/webp",".png":"image/png",
                      ".ico":"image/x-icon",".woff2":"font/woff2"}[file.suffix]
                if mime.startswith("text/"):
                    mime+="; charset=utf-8"
                return self.send_data(file.read_bytes(),mime)
        return self.send_data({"error":"没有这个页面。"},status=404)

    def do_POST(self):
        if not self.check_local() or self.headers.get("X-Table")!="3":
            # Chrome and Python can send the body just after the headers.
            # Closing a socket with unread bytes can turn a 403 into WSAECONNABORTED.
            # Drain only a bounded, declared local body, without parsing or dispatch.
            if self.check_local() and not self.headers.get("Transfer-Encoding"):
                size=self.headers.get("Content-Length","")
                if re.fullmatch(r"[0-9]{1,5}",size) and 0<int(size)<=32768:
                    if hasattr(self.connection,"settimeout"):
                        self.connection.settimeout(1)
                    try:
                        self.rfile.read(int(size))
                    except OSError:
                        pass
            return self.send_data({"error":"请从本机页面访问。"},status=403)
        if self.headers.get_content_type()!="application/json":
            return self.send_data({"error":"需要 JSON 请求。"},status=415)
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 1<=size<=32768:
                raise ValueError()
            data=json.loads(self.rfile.read(size).decode("utf-8"),object_pairs_hook=unique_keys)
            if not isinstance(data,dict):
                raise ValueError()
        except (ValueError,RecursionError):
            return self.send_data({"error":"请求格式无效。"},status=400)
        ticket=self.headers.get("Authorization","").removeprefix("Bearer ")
        store=self.server.store
        try:
            if self.path=="/api/new":
                obj=store.create(data)
            elif self.path=="/api/archived":
                obj=store.archive_status(ticket)
            elif self.path=="/api/archive":
                obj=store.archive(ticket,data)
            elif self.path=="/api/state":
                obj=store.get(ticket)
            elif self.path=="/api/host":
                obj=store.host(ticket,data)
            elif self.path=="/api/address":
                obj=store.address(ticket,data)
            elif self.path=="/api/stitch":
                if self.headers.get_all("Authorization") != ["Bearer " + ticket]:
                    ticket=""
                obj=store.stitch(ticket,data)
            elif self.path=="/api/page":
                if self.headers.get_all("Authorization") != ["Bearer " + ticket]:
                    ticket=""
                obj=store.page(ticket,data)
            elif self.path=="/api/action":
                obj=store.mutate(ticket,data)
            elif self.path=="/api/feedback":
                obj=store.report(ticket,data)
            elif self.path=="/api/review":
                obj=store.review(ticket,data)
            else:
                return self.send_data({"error":"没有这个入口。"},status=404)
        except Invalid as e:
            return self.send_data({"error":str(e)},status=409 if isinstance(e,Conflict) else 400)
        except Exception as e:
            print("本机请求异常",type(e).__name__,file=sys.stderr)
            return self.send_data({"error":"本轮处理失败，请刷新查看存档。"},status=500)
        return self.send_data(obj)
