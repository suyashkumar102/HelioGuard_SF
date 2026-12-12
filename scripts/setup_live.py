"""Copy pinned model bundle and compatibility report from the checkpoint into their expected paths.

Run this once after cloning, before starting the live collector or experimental API.
The checkpoint lives at experiments/outputs/phase5/checkpoint/ and is gitignored along with the
destination paths — this script bridges that gap so every teammate can run live forecasting locally.

Usage (from repo root):
    python scripts/setup_live.py
"""

from hashlib import sha256
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]

COPIES = [
    (
        "experiments/outputs/phase5/checkpoint/artifacts/phase3/goes18-research-4e5f108087050724/manifest.json",
        "artifacts/phase3/goes18-research-4e5f108087050724/manifest.json",
        "b3e4bb5fb61ee574c6cb82d952b6990baf717f124e4621c7b7075e621bd53931",
    ),
    (
        "experiments/outputs/phase5/checkpoint/artifacts/phase3/goes18-research-4e5f108087050724/model.json",
        "artifacts/phase3/goes18-research-4e5f108087050724/model.json",
        "931c640b55912d5eceb54e3e6de85ecd085957044c0baf06189e4882703767f1",
    ),
    (
        "experiments/outputs/phase5/checkpoint/experiments/outputs/p45-live/compatibility-v2.json",
        "experiments/outputs/p45-live/compatibility-v2.json",
        "7383b0cae4b51886129f16613cd8494337ff0f32616c22235bb478392ed272ff",
    ),
    (
        "experiments/outputs/phase5/checkpoint/experiments/outputs/p45-warning/v2/report.json",
        "experiments/outputs/p45-warning/v2/report.json",
        "ad8157cb89c64a53ed62435d07d5b6327c6758d50cb2698a980bc27d9304f32d",
    ),
]


def verify(path: Path, expected: str) -> bool:
    return sha256(path.read_bytes()).hexdigest() == expected


def main() -> None:
    errors = []
    for src_rel, dst_rel, expected_hash in COPIES:
        src = ROOT / src_rel
        dst = ROOT / dst_rel

        if not src.exists():
            errors.append(f"MISSING source: {src_rel}")
            continue

        if not verify(src, expected_hash):
            errors.append(f"HASH MISMATCH on source: {src_rel}")
            continue

        if dst.exists() and verify(dst, expected_hash):
            print(f"  already OK  {dst_rel}")
            continue

        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

        if verify(dst, expected_hash):
            print(f"  copied      {dst_rel}")
        else:
            errors.append(f"COPY FAILED or hash wrong after copy: {dst_rel}")

    if errors:
        print("\nErrors:", file=sys.stderr)
        for e in errors:
            print(f"  {e}", file=sys.stderr)
        sys.exit(1)

    print("\nAll artifacts in place. You can now run the live collector and API:")
    print()
    print("  Terminal 1 — collector:")
    print("    python -m helioguard.service.live \\")
    print("      --ledger data/processed/helioguard-p45-experimental.sqlite3 \\")
    print("      --captures data/raw/p45-live \\")
    print("      --bundle artifacts/phase3/goes18-research-4e5f108087050724/manifest.json \\")
    print("      --bundle-sha256 b3e4bb5fb61ee574c6cb82d952b6990baf717f124e4621c7b7075e621bd53931 \\")
    print("      --experimental-compatibility experiments/outputs/p45-live/compatibility-v2.json \\")
    print("      --compatibility-sha256 7383b0cae4b51886129f16613cd8494337ff0f32616c22235bb478392ed272ff \\")
    print("      --poll-seconds 60 --verify-experimental")
    print()
    print("  Terminal 2 — API + frontend:")
    print("    npm --prefix frontend run build  # once")
    print("    HELIOGUARD_LEDGER_PATH=data/processed/helioguard-p45-experimental.sqlite3 \\")
    print("    HELIOGUARD_WEB_ROOT=frontend/dist \\")
    print("    HELIOGUARD_REPLAY_CONTEXT_HOURS=168 \\")
    print("    HELIOGUARD_WARNING_PREVIEW_PATH=experiments/outputs/p45-warning/v2/report.json \\")
    print("    HELIOGUARD_WARNING_PREVIEW_SHA256=ad8157cb89c64a53ed62435d07d5b6327c6758d50cb2698a980bc27d9304f32d \\")
    print("    python -m uvicorn helioguard.api:app --host 127.0.0.1 --port 8000")
    print()
    print("  Then open http://127.0.0.1:8000/live")


if __name__ == "__main__":
    main()
