from argparse import ArgumentParser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


def build_handler(root: Path):
    root = Path(root).resolve()
    if not (root / "index.html").is_file():
        raise FileNotFoundError(f"Candidate index is missing: {root / 'index.html'}")

    class SpaHandler(SimpleHTTPRequestHandler):
        def send_head(self):
            request_path = urlsplit(self.path).path
            target = Path(self.translate_path(request_path))
            if not target.exists() and "text/html" in self.headers.get("Accept", ""):
                self.path = "/index.html"
            return super().send_head()

    return partial(SpaHandler, directory=str(root))


def main():
    parser = ArgumentParser(description="Serve the isolated TKT-AI-104 frontend candidate.")
    parser.add_argument("--port", type=int, default=4173)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent / "dist")
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), build_handler(args.root))
    print(f"READY http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

