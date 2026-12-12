"""Run the deterministic offline replay and disposable-ledger smoke check."""

from contextlib import closing
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from helioguard.api import create_app
from helioguard.config import Settings
from helioguard.service.cases import BUNDLE, _unpack, research_ledger


EXPECTED = {
    "aug-07": (0.7917750484755661, "M3.9"),
    "aug-02": (0.29009555269239656, "M2.9"),
}


def check() -> None:
    with closing(research_ledger()) as study:
        if study.connection.execute("SELECT count(*) FROM cases").fetchone()[0] != 2:
            raise RuntimeError("incomplete research checkpoint")

    with TemporaryDirectory(prefix="helioguard-offline-") as folder:
        manifest = (BUNDLE / "manifest.json").read_bytes()
        missing = Path(folder) / "missing"
        missing.mkdir()
        (missing / "manifest.json").write_bytes(manifest)
        missing_output = Path(folder) / "missing-output.db"
        try:
            _unpack(missing, missing_output)
        except FileNotFoundError:
            if missing_output.exists():
                raise RuntimeError("missing checkpoint caused a partial write")
        else:
            raise RuntimeError("missing checkpoint archive was accepted")

        damaged = Path(folder) / "damaged"
        damaged.mkdir()
        (damaged / "manifest.json").write_bytes(manifest)
        # Keep the size valid so this fixture exercises the digest check.
        with (damaged / "research.xz").open("wb") as archive:
            archive.truncate((BUNDLE / "research.xz").stat().st_size)
        damaged_output = Path(folder) / "damaged-output.db"
        try:
            _unpack(damaged, damaged_output)
        except ValueError as error:
            if str(error) != "Research checkpoint checksum mismatch" or damaged_output.exists():
                raise RuntimeError("damaged checkpoint was not rejected by the checksum check") from error
        else:
            raise RuntimeError("damaged checkpoint archive was accepted")

        unsupported = Path(folder) / "unsupported.sqlite3"
        with closing(sqlite3.connect(unsupported)) as connection:
            connection.execute("PRAGMA user_version=99")
        unsupported_settings = Settings(_env_file=None, ledger_path=unsupported, web_root=None)
        with TestClient(create_app(unsupported_settings)) as client:
            if client.get("/api/v1/forecasts/latest").status_code != 503:
                raise RuntimeError("unsupported ledger schema was not rejected")

        settings = Settings(_env_file=None, ledger_path=Path(folder) / "live.sqlite3", web_root=None)
        for _ in range(2):
            with TestClient(create_app(settings)) as client:
                if client.get("/health").json() != {"status": "ok"}:
                    raise RuntimeError("health check failed")
                if client.get("/api/v1/forecasts/latest").json()["forecast"] is not None:
                    raise RuntimeError("disposable ledger was not empty")
                if client.get("/api/v1/cases/unknown").status_code != 404:
                    raise RuntimeError("unknown case was not rejected")
                if client.get("/api/v1/replays/unknown", params={"as_of": "2025-08-07T03:00:00Z"}).status_code != 404:
                    raise RuntimeError("unknown replay was not rejected")
                for slug, (probability, reported_class) in EXPECTED.items():
                    path = f"/api/v1/cases/{slug}"
                    response = client.get(path)
                    response.raise_for_status()
                    case = response.json()
                    if case["forecast"]["probability"] != probability or case["result"] is not None:
                        raise RuntimeError(f"probability mismatch for {slug}")
                    early = client.get(path, params={"view": "scored", "as_of": case["forecast"]["horizon_end_utc"]})
                    early.raise_for_status()
                    if early.json() != case:
                        raise RuntimeError(f"scored replay changed or revealed evidence early for {slug}")
                    mature = client.get(path, params={"view": "scored", "as_of": case["review_at_utc"]})
                    mature.raise_for_status()
                    scored = mature.json()
                    result = scored.pop("result")
                    if not result or result["event"]["reported_class"] != reported_class or dict(scored, result=None) != case:
                        raise RuntimeError(f"wrong verified outcome or changed forecast for {slug}")
                    if client.get(path).json() != case:
                        raise RuntimeError(f"as-issued replay retained a verified outcome for {slug}")


if __name__ == "__main__":
    check()
    print("offline replay check passed")
