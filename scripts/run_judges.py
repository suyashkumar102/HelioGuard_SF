"""Start the NOAA collector and upload-enabled dashboard in one terminal."""

from argparse import ArgumentParser
from errno import EADDRINUSE
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import webbrowser

import uvicorn

# PyCharm may use an interpreter with an editable install from another checkout.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from helioguard.api import create_app
from helioguard.models.live_transfer import load_experimental_bundle
from helioguard.service.forecast_lab import TRANSFER_SHA
from helioguard.config import Settings
from helioguard.service.upload_forecast import MANIFEST, MANIFEST_SHA256


CAPTURES = ROOT / "data/raw/p45-live-refit"
LEDGER = ROOT / "data/processed/helioguard-p45-refit.sqlite3"
FRONTEND = ROOT / "frontend/dist"
COMPATIBILITY = MANIFEST.with_name("live-compatibility.json")
COLLECTOR = [
    sys.executable, "-m", "helioguard.service.live",
    "--ledger", str(LEDGER),
    "--captures", str(CAPTURES),
    "--bundle", str(ROOT / MANIFEST),
    "--bundle-sha256", MANIFEST_SHA256,
    "--experimental-compatibility", str(ROOT / COMPATIBILITY),
    "--compatibility-sha256", TRANSFER_SHA,
    "--poll-seconds", "60",
]


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--open", action="store_true", help="Open this server in your default browser")
    args = parser.parse_args()
    os.chdir(ROOT)
    if not (FRONTEND / "index.html").is_file():
        raise SystemExit("Build the dashboard once with: npm --prefix frontend run build")

    try:
        import netCDF4
        import python_multipart
    except ImportError as error:
        raise SystemExit('Install upload dependencies with: python -m pip install -e ".[upload]"') from error
    try:
        load_experimental_bundle(ROOT / MANIFEST, parent_sha256=MANIFEST_SHA256,
                                 evidence_path=ROOT / COMPATIBILITY, evidence_sha256=TRANSFER_SHA)
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as error:
        raise SystemExit(f"Cannot verify the model in {ROOT / MANIFEST.parent}: {error}") from error

    app = create_app(Settings(
        upload_forecast_manifest_path=ROOT / MANIFEST,
        upload_forecast_manifest_sha256=MANIFEST_SHA256,
        forecast_lab_snapshot_dir=CAPTURES / "snapshots",
        forecast_lab_scenario_source=None,
        forecast_lab_manifest_path=None,
        forecast_lab_manifest_sha256=None,
        forecast_lab_compatibility_path=ROOT / COMPATIBILITY,
        ledger_path=LEDGER,
        web_root=FRONTEND,
        offline_demo=False,
        upload_forecast_enabled=True,
        replay_context_hours=168,
    ))
    collector_env = {
        **os.environ,
        "PYTHONPATH": str(ROOT / "src"),
        "HELIOGUARD_LEDGER_PATH": str(ROOT / "data/processed/helioguard.sqlite3"),
    }
    with socket.socket() as listener:
        try:
            listener.bind(("127.0.0.1", 7188))
        except OSError as error:
            if error.errno not in (EADDRINUSE, 10048):
                raise
            listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        listener.listen()
        url = f"http://127.0.0.1:{port}/live"
        print(f"Verified GOES-18 model. Open {url}", flush=True)
        print("Keep this terminal open. Press Ctrl+C to stop the dashboard and NOAA collector.", flush=True)
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        with subprocess.Popen(COLLECTOR, env=collector_env, creationflags=flags) as collector:
            try:
                if args.open:
                    webbrowser.open(url)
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
