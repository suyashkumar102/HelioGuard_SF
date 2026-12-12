"""Start the local dashboard in a browser, including on an offline judging laptop."""

import argparse
from contextlib import closing
from pathlib import Path
import socket
import sys
import tempfile
import webbrowser

import uvicorn

from helioguard.api import create_app
from helioguard.config import Settings
from helioguard.service.cases import research_ledger


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    print("Checking the local research archive…", flush=True)
    with closing(research_ledger()) as study:
        if study.connection.execute("SELECT count(*) FROM cases").fetchone()[0] != 2:
            raise RuntimeError("Incomplete case archive")
    with tempfile.TemporaryDirectory(prefix="hg-demo-") as folder, socket.socket() as listener:
        preview = root / "warning-preview/report.json"
        preview_digest = preview.with_suffix(".sha256")
        settings = Settings(
            _env_file=None, web_root=root / "frontend/dist", ledger_path=Path(folder) / "live.db",
            replay_context_hours=168, allowed_origins=(), offline_demo=True,
            warning_preview_path=preview if preview_digest.is_file() else None,
            warning_preview_sha256=preview_digest.read_text(encoding="ascii") if preview_digest.is_file() else None,
        )
        app = create_app(settings)
        listener.bind(("127.0.0.1", args.port))
        listener.listen()
        url = f"http://127.0.0.1:{listener.getsockname()[1]}/"
        print(f"Open {url} in a browser. Keep this window open. Press Ctrl+C to stop.", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        config = uvicorn.Config(app, loop="asyncio", http="h11", ws="none", access_log=False)
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == "__main__":
    main()
