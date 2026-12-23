import contextlib
import http.server
import json
import os
import subprocess
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLOOD = str(ROOT / "blood/build/goodlinksctl")
INSTALLED = os.environ.get(
    "GOODLINKSCTL_ORIGINAL", str(Path.home() / ".local/share/uv/tools/goodlinksctl/bin/goodlinksctl")
)
TOKEN = "test-token"
SEEN_HEADERS = ("Accept", "Accept-Encoding", "Authorization", "Connection", "Host", "User-Agent")

LINK = {
    "id": "A1", "url": "https://example.com/a?b=c&d", "title": "Café 'quoted' \n\t\x01\x7f 📷 </x>", "tags": ["b", "a"],
    "read": False, "starred": True, "wordCount": 1200, "readAt": None, "progress": 0.25, "meta": {}, "more": [], "Zed": 1,
    "summary": 'double " and back \\ slash',
}
PAGE = {"hasMore": True, "extra": 1, "data": [LINK, {**LINK, "id": "é"}]}
READS = [
    ["--json"], ["tags", "list", "--json"], ["--json", "lists", "list"], ["links", "current", "--json"],
    ["links", "get", "A1", "--json"], ["links", "get", "a/b c?é", "--json"], ["links", "list", "--json"],
    ["links", "search", "--search", "café au~lait & +more", "--limit", "3", "--json"],
    ["links", "list", "--tag", "x y", "--tag", "z", "--read", "true", "--starred", "false", "--json"],
    ["links", "list", "--tagged", "true", "--highlighted", "false", "--word-count-min", "5", "--word-count-max", "9", "--json"],
    ["links", "list", "--sort", "titleZ", "--offset", "40", "--json"],
    ["lists", "query", "starred", "--json"], ["lists", "query", "all", "--include-read", "--tag", "x", "--search", "y", "--json"],
    ["highlights", "list", "--json"], ["highlights", "search", "--query", "a b", "--note", "n", "--content", "c", "--json"],
    ["highlights", "list", "--link-id", "A 1", "--sort", "linkID", "--limit", "1000", "--json"],
]
OTHERS = [
    ["tags", "list"], ["links", "list"], ["links", "get", "A1"], ["links", "get", "--json"], ["links", "get", "A1", "B2", "--json"],
    ["links", "get", "--url", "https://e.com", "--json"], ["links", "list", "--limit", "0", "--json"], ["links", "list", "--limit", "x", "--json"],
    ["links", "list", "--limit", "007", "--json"], ["links", "list", "--sort", "nope", "--json"], ["links", "list", "--read", "YES", "--json"],
    ["links", "list", "--sear", "x", "--json"], ["links", "list", "--search=x", "--json"], ["links", "list", "--search", "", "--json"],
    ["links", "list", "--search", "a", "--search", "b", "--json"], ["links", "list", "--word-count-min", "9", "--word-count-max", "5", "--json"],
    ["links", "list", "--added-after", "2026-01-01T00:00:00Z", "--json"], ["links", "list", "--max-items", "1", "--json"],
    ["lists", "query", "mine", "--json"], ["tag", "list", "--json"], ["tags", "lst", "--json"], ["tags", "--json"], ["tags", "list", "x", "--json"],
    ["--version"], ["--output-format", "json", "tags", "list"], ["--output-format=nope", "tags", "list"], ["--no-color", "--json", "tags", "list"],
    ["--json", "tags", "list", "--timeout", "3"], ["schema", "link", "--json"], ["nonsense", "--json"], ["--json", "--", "tags", "list"],
]
ODD = {
    "empty list": b"[]", "empty object": b"{}", "string": b'"x"', "number": b"12", "null": b"null", "spaces": b" [ 1 , 2 ]\n",
    "no data": b'{"hasMore":true}', "data not list": b'{"data":{},"hasMore":true}', "hasMore not bool": b'{"data":[],"hasMore":1}',
    "empty page": b'{"data":[],"hasMore":false}', "numbers": b"[-0,1.50,1e5,1E400,0.00001,12345678901234567890,1.0,-2.5,100.25]",
    "nan": b"[NaN]", "repeated key": b'{"a":1,"a":2}', "escaped key": json.dumps({"é": 1, "a": 2}).encode(),
    "escapes": json.dumps(["é/😀\b\f\x00\x1f"]).replace("/", chr(92) + "/").encode(), "lone surrogate": json.dumps([chr(0xD800)]).encode(),
    "not json": b"<html>", "cut": b'{"data":[1', "trailing": b"[] x", "not utf-8": b'["\xff"]', "deep": b"[" * 80 + b"]" * 80,
    "key order": json.dumps({"b": 1, "B": 2, "a": 3, "é": 4, "z": 5, "😀": 6, "｡": 7}, ensure_ascii=False).encode(), "nothing": b"",
    "large": json.dumps({"data": [LINK] * 4000, "hasMore": False}, ensure_ascii=False).encode(),
}


@contextlib.contextmanager
def fake_server(reply, status=200, how="length"):
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            asked.append([self.command, self.path, {name: self.headers.get(name) for name in SEEN_HEADERS}])
            self.close_connection = True
            if how == "hang up":
                return
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            if how == "redirect":
                self.send_header("Location", "/elsewhere")
            if how == "chunked":
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                for at in range(0, len(reply), 1000):
                    piece = reply[at:at + 1000]
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
                self.wfile.write(b"0\r\n\r\n")
                return
            if how != "to the end":
                self.send_header("Content-Length", str(len(reply) + (5 if how == "short" else 0)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    try:
        yield server.server_address[1], asked
    finally:
        server.shutdown()
        server.server_close()


def run(program, original, args, reply, status=200, how="length", env={}, host="localhost"):
    with fake_server(reply, status, how) as (port, asked):
        base = {key: value for key, value in os.environ.items() if not key.startswith("GOODLINKS")}
        env = {**base, "GOODLINKS_TOKEN": TOKEN, "GOODLINKS_API_URL": f"http://{host}:{port}/api/v1", "GOODLINKSCTL_ORIGINAL": original, **env}
        done = subprocess.run([program, *args], capture_output=True, env=env, stdin=subprocess.DEVNULL, timeout=60)
        hide = lambda text: text.replace(str(port).encode(), b"PORT")
        return done.returncode, hide(done.stdout), hide(done.stderr), json.loads(json.dumps(asked[-1:]).replace(str(port), "PORT"))


def body_for(args):
    if "tags" in args:
        return json.dumps(["b", "a", "é"]).encode()
    if args[:3] == ["--json", "lists", "list"]:
        return json.dumps([{"name": "Unread", "id": "unread"}]).encode()
    if "get" in args or "current" in args:
        return json.dumps(LINK, ensure_ascii=False).encode()
    return json.dumps(PAGE).encode()


def main():
    page, whole = ["links", "list", "--json"], ["tags", "list", "--json"]
    cases = [(args, body_for(args), {}) for args in READS + OTHERS]
    cases += [(args, reply, {}) for reply in ODD.values() for args in (page, whole)]
    cases += [(args, body_for(args), {"how": how}) for how in ("chunked", "to the end", "short", "hang up") for args in (page, whole)]
    cases += [(whole, b'{"error":"no"}', {"status": status}) for status in (201, 204, 400, 401, 404, 500)]
    cases += [(whole, b"", {"status": 302, "how": "redirect"}), (whole, body_for(whole), {"host": "127.0.0.1"})]
    cases += [(whole, body_for(whole), {"env": env}) for env in (
        {"GOODLINKS_TIMEOUT": "4"}, {"GOODLINKS_TIMEOUT": "x"}, {"GOODLINKS_TOKEN": " padded "}, {"GOODLINKS_TOKEN": "a\tb"},
        {"GOODLINKS_API_URL": "http://example.com/api/v1"}, {"GOODLINKS_API_URL": "http://localhost:1/api/v1"}, {"GOODLINKS_API_URL": ""},
    )]
    failed = []
    for args, reply, how in cases:
        want = run(INSTALLED, INSTALLED, args, reply, **how)
        got = run(BLOOD, INSTALLED, args, reply, **how)
        if want != got:
            failed.append({"args": args, "reply": repr(reply)[:80], "how": str(how), "want": repr(want)[:500], "got": repr(got)[:500]})
    alone = [args for args in READS if run(BLOOD, "/usr/bin/false", args, body_for(args))[0] == 0]
    report = {"cases": len(cases), "same": len(cases) - len(failed), "answered directly": f"{len(alone)}/{len(READS)}", "failed": failed}
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 1 if failed or len(alone) != len(READS) else 0


if __name__ == "__main__":
    raise SystemExit(main())
