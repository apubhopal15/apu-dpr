from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


HOST = "0.0.0.0"
PORT = 8080
APP_FILE = "labour_mobile_app.html"


class VLDDHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/", "/app", "/vldd"):
            self.path = f"/{APP_FILE}"
        return super().do_GET()


def main():
    root = Path(__file__).resolve().parent
    server = ThreadingHTTPServer((HOST, PORT), VLDDHandler)
    print(f"VLDD app running from: {root}")
    print(f"Open on this computer: http://127.0.0.1:{PORT}")
    print(f"Open from mobile on same Wi-Fi: http://YOUR-COMPUTER-IP:{PORT}")
    print("Press Ctrl+C to stop.")
    server.serve_forever()


if __name__ == "__main__":
    main()
