import argparse
import csv
import errno
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_rows(root: Path) -> list[dict]:
    results = {r["id"]: r for r in read_csv(root / "results.csv")}
    rows = []
    for claim in read_csv(root / "claims.csv"):
        result = results.get(claim["id"])
        if result is None:
            continue
        rows.append({
            "id": claim["id"],
            "employee": claim["employee"],
            "date": claim["submitted_date"],
            "description": claim["description"],
            "claimed": claim["amount_eur"],
            "document": claim["document"],
            "has_pdf": (root / "documents" / claim["document"]).is_file(),
            "category": result["category"],
            "amount": result["amount_eur"],
            "decision": result["decision"],
            "reasoning": result["reasoning"],
        })
    return rows


def respond(path: str, root: Path = ROOT) -> tuple[int, str, bytes]:
    if path == "/":
        return 200, "text/html; charset=utf-8", (ROOT / "ui.html").read_bytes()
    if path == "/api/claims":
        try:
            rows = load_rows(root)
        except FileNotFoundError as e:
            message = f"{Path(e.filename).name} not found. Run python main.py first."
            return 404, "application/json", json.dumps({"error": message}).encode()
        return 200, "application/json", json.dumps(rows).encode()
    if path.startswith("/documents/"):
        name = path.removeprefix("/documents/")
        # Only files listed in claims.csv are served, so a crafted path can't reach .env.
        if name in {c["document"] for c in read_csv(root / "claims.csv")}:
            pdf = root / "documents" / name
            if pdf.is_file():
                return 200, "application/pdf", pdf.read_bytes()
    return 404, "text/plain; charset=utf-8", b"Not found"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, content_type, body = respond(self.path.split("?")[0])
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Browse the results of the last run.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError as e:
        if e.errno == errno.EADDRINUSE:
            parser.exit(1, f"Port {args.port} is already used by another program.\n"
                           f"Stop that program, or run: python ui.py --port {args.port + 1}\n")
        parser.exit(1, f"Could not start on port {args.port}: {e.strerror}\n")
    print(f"Open http://127.0.0.1:{args.port} (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
