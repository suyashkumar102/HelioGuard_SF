"""Bundle the production dashboard, frozen historical checkpoint and Python runtime."""

from importlib.metadata import distribution
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "experiments/outputs/portable"
APP = OUTPUT / "HelioGuard"


def build(warning_preview=None, warning_preview_sha256=None):
    if sys.platform != "win32":
        raise SystemExit("Build this Windows package on Windows.")
    if not (ROOT / "frontend/dist/index.html").exists():
        raise SystemExit("Build the production frontend first.")
    command = [
        sys.executable, "-m", "PyInstaller", "--onedir", "--name", APP.name,
        "--distpath", str(OUTPUT), "--workpath", str(ROOT / "build/portable"),
        "--specpath", str(ROOT / "build"), "--log-level", "WARN",
        "--paths", str(ROOT / "src"),
        "--add-data", f"{ROOT / 'frontend/dist'}:frontend/dist",
        "--add-data", f"{ROOT / 'src/helioguard/demo'}:helioguard/demo",
        "--hidden-import", "uvicorn.loops.asyncio", "--hidden-import", "uvicorn.protocols.http.h11_impl",
    ]
    if warning_preview is not None:
        if warning_preview.name != "report.json" or sha256(warning_preview.read_bytes()).hexdigest() != warning_preview_sha256:
            raise SystemExit("Supply a pinned warning preview named report.json.")
        command.extend(["--add-data", f"{warning_preview.resolve()}:warning-preview"])
        digest_path = OUTPUT / "report.sha256"
        digest_path.parent.mkdir(parents=True, exist_ok=True)
        digest_path.write_text(warning_preview_sha256, encoding="ascii")
        command.extend(["--add-data", f"{digest_path}:warning-preview"])
    for module in ("numpy", "scipy", "sklearn", "lightgbm", "xgboost", "pytest", "netCDF4",
                   "tkinter", "IPython", "matplotlib", "imageio_ffmpeg"):
        command.extend(["--exclude-module", module])
    subprocess.run([*command, str(ROOT / "scripts/demo.py")], cwd=ROOT, check=True)
    notices = APP / "licenses"
    notices.mkdir(exist_ok=True)
    shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", notices / "Python.txt")
    for name in ("fastapi", "starlette", "pydantic", "pydantic_core", "typing_extensions",
                 "typing-inspection", "anyio", "h11", "click", "idna", "colorama", "annotated-types",
                 "annotated-doc", "python-dotenv", "pydantic-settings", "uvicorn", "pyinstaller"):
        package = distribution(name)
        for entry in package.files:
            if entry.name.lower().startswith(("license", "copying", "notice")):
                shutil.copy(package.locate_file(entry), notices / f"{name}-{package.version}-{entry.name}")
    shutil.copy(ROOT / "THIRD_PARTY_NOTICES.md", APP)
    shutil.copy(ROOT / "docs/RETROSPECTIVE_RESULTS.md", APP)
    shutil.copy(ROOT / "docs/DEMO.md", APP / "START-HERE.txt")
    print(shutil.make_archive(str(OUTPUT / "HelioGuard-Windows-x64"), "zip", OUTPUT, APP.name))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--warning-preview", type=Path)
    parser.add_argument("--warning-preview-sha256")
    args = parser.parse_args()
    build(args.warning_preview, args.warning_preview_sha256)
