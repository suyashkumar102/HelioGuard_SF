"""Start the NOAA collector and upload-enabled dashboard in one terminal."""

from errno import EADDRINUSE
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys

import uvicorn

from helioguard.api import create_app
from helioguard.config import Settings
from helioguard.service.upload_forecast import MANIFEST, MANIFEST_SHA256


ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "data/processed/helioguard-p45-refit.sqlite3"
FRONTEND = ROOT / "frontend/dist"
COMPATIBILITY = MANIFEST.with_name("live-compatibility.json")
COLLECTOR = [
    sys.executable, "-m", "helioguard.service.live",
    "--ledger", str(LEDGER),
    "--captures", str(ROOT / "data/raw/p45-live-refit"),
    "--bundle", str(ROOT / MANIFEST),
    "--bundle-sha256", MANIFEST_SHA256,
    "--experimental-compatibility", str(ROOT / COMPATIBILITY),
    "--compatibility-sha256", "94e817471f9d933470c8645f739b6e43d2935dfa180b6d4f44c77d16527796b5",
    "--poll-seconds", "60",
]


def main() -> None:
    os.chdir(ROOT)
    if not (FRONTEND / "index.html").is_file():
        raise SystemExit("Build the dashboard once with: npm --prefix frontend run build")

    app = create_app(Settings(
        ledger_path=LEDGER,
        web_root=FRONTEND,
        offline_demo=False,
        upload_forecast_enabled=True,
        replay_context_hours=168,
    ))
    collector_env = {**os.environ, "HELIOGUARD_LEDGER_PATH": str(ROOT / "data/processed/helioguard.sqlite3")}
    with socket.socket() as listener:
        try:
            listener.bind(("127.0.0.1", 8034))
        except OSError as error:
            if error.errno not in (EADDRINUSE, 10048):
                raise
            listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        listener.listen()
        print(f"Open http://127.0.0.1:{port}/live", flush=True)
        print("Keep this terminal open. Press Ctrl+C to stop the dashboard and NOAA collector.", flush=True)
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        with subprocess.Popen(COLLECTOR, env=collector_env, creationflags=flags) as collector:
            try:
                config = uvicorn.Config(app, loop="asyncio", http="h11", ws="none", access_log=False)
                uvicorn.Server(config).run(sockets=[listener])
            except KeyboardInterrupt:
                pass
            finally:
                if collector.poll() is None and os.name == "nt":
                    # Signal the whole group, including the venv's Python child.
                    try:
                        collector.send_signal(signal.CTRL_BREAK_EVENT)
                        collector.wait(timeout=5)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
                if collector.poll() is None:
                    collector.terminate()


if __name__ == "__main__":
    main()
