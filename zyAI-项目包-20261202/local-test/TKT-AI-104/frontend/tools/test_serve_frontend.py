import importlib.util
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path


class CandidateServerTest(unittest.TestCase):
    def test_serves_assets_and_falls_back_to_index_for_html_routes(self):
        module_path = Path(__file__).resolve().parents[1] / "serve_frontend.py"
        spec = importlib.util.spec_from_file_location("serve_frontend", module_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        root = Path(__file__).resolve().parent / "fixtures" / "server-dist"
        server = ThreadingHTTPServer(("127.0.0.1", 0), module.build_handler(root))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urllib.request.urlopen(f"{base}/asset.txt") as response:
                self.assertEqual(response.read(), b"asset\n")
            request = urllib.request.Request(
                f"{base}/content/unknown",
                headers={"Accept": "text/html"},
            )
            with urllib.request.urlopen(request) as response:
                self.assertEqual(response.read(), b"<h1>candidate</h1>\n")
            with self.assertRaises(urllib.error.HTTPError) as missing:
                urllib.request.urlopen(f"{base}/missing.js")
            self.assertEqual(missing.exception.code, 404)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
