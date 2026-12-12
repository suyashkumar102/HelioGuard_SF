"""Export a read-only, research-only checkpoint from the verified Phase 3 run."""

from contextlib import closing
from hashlib import sha256
import json
import lzma
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from helioguard.service.storage import Ledger

RUN = "goes18-research-4e5f108087050724"
ROOT = Path("experiments/outputs/phase3-v1")
DEST = Path("src/helioguard/demo")
DIGESTS = {
    "audit-predictions.jsonl": "2194d6a800f08a596838d1ca1d56b8980dded6d521cc2751ed2863ff3088cd63",
    "verification.json": "a409a21129a5e971b3c86429e03a605b6c97d2f8f7cdc087a3809be6e3f10e33",
    "editions.json": "1ee99e6b6ecbd7ec4be5ec64f579a770a88cebe080df2d2b411dc01525304008",
    "late-2025-labels.jsonl": "dbc7abe077c442b21f604a3d3e6f24917046d76d6c464c48701e07591641fdac",
}
CASES = {"aug-07": "2025-08-07T03:00:00Z", "aug-02": "2025-08-02T20:00:00Z"}


def export(output: Path):
    for name, digest in DIGESTS.items():
        if sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Expected frozen Phase 3 inputs for {name}")
    scores = {r["issue_id"]: r["probabilities"] for r in map(json.loads, (ROOT / "audit-predictions.jsonl").read_bytes().splitlines())}
    editions = json.loads((ROOT / "editions.json").read_bytes())
    events = {e["event_id"]: e for d in editions.values() if d["usable"] for e in d["events"]}
    confirmed = {r["issue_id"]: r["y"] for r in map(json.loads, (ROOT / "late-2025-labels.jsonl").read_bytes().splitlines())}
    study = json.loads((ROOT / "verification.json").read_bytes())
    with closing(Ledger(output)) as target:
        db = target.connection
        source = Path("data/processed/helioguard.sqlite3").resolve()
        if not source.is_file():
            raise ValueError("Publish the verified research run before export")
        db.execute("ATTACH DATABASE ? AS src", (str(source),))
        with target.transaction():
            for table in ("runs", "verification", "forecasts"):
                db.execute(f"INSERT INTO main.{table} SELECT * FROM src.{table} WHERE run_id=?", (RUN,))
            db.execute("""INSERT INTO main.outcome_revisions SELECT r.* FROM src.outcome_revisions r
                          JOIN main.forecasts f USING(forecast_id)""")
            db.execute("""INSERT INTO main.observations SELECT * FROM src.observations
                          WHERE stream=? ORDER BY sample, band""", (RUN,))
            if (target.verification(RUN) != study or study["run_id"] != RUN
                    or db.execute("SELECT count(*) FROM main.observations").fetchone()[0] != 449280):
                raise ValueError("Incomplete study or observation grid")
            db.execute("""CREATE TABLE cases (slug TEXT PRIMARY KEY, forecast_id TEXT REFERENCES forecasts,
                          persistence REAL, event TEXT)""")
            attempts = 0
            for row in db.execute("SELECT payload FROM main.forecasts ORDER BY issued_at_utc"):
                attempts += 1
                forecast = json.loads(row[0])
                key = forecast["issue_id"]
                if forecast["mode"] != "hindcast" or forecast["issued_at_utc"] >= "2026-01-01":
                    raise ValueError("Out-of-scope forecast")
                if forecast["probability"] is None:
                    continue
                methods = scores.pop(key)
                if abs(forecast["probability"] - methods["selected"]) > 1e-10:
                    raise ValueError(f"Forecast mismatch at {key}")
                if forecast["issued_at_utc"] not in CASES.values():
                    continue
                slug = next(k for k, value in CASES.items() if value == forecast["issued_at_utc"])
                fid = forecast["forecast_id"]
                label = json.loads(db.execute("SELECT payload FROM main.outcome_revisions WHERE forecast_id=?", (fid,)).fetchone()[0])
                event_id, = label["event_ids"]
                event = events[event_id]
                if (confirmed.get(key) != label["y"] or label["issue_id"] != key
                        or event["available_at_utc"] > label["mature_at_utc"]
                        or not forecast["issued_at_utc"] < event["onset_at_utc"] <= forecast["horizon_end_utc"]):
                    raise ValueError("Case evidence does not agree")
                db.execute("INSERT INTO cases VALUES (?,?,?,?)",
                           (slug, fid, methods["xrs_persistence"], json.dumps(event, sort_keys=True)))
            if (scores or attempts != 3575 or db.execute("SELECT count(*) FROM cases").fetchone()[0] != len(CASES)
                    or db.execute("SELECT count(*) FROM main.outcome_revisions").fetchone()[0] != 3552):
                raise ValueError("Incomplete forecast or label grid")
        db.execute("DETACH DATABASE src")
        db.execute("PRAGMA journal_mode=DELETE")
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Corrupt checkpoint")


if __name__ == "__main__":
    DEST.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=DEST) as folder:
        raw = Path(folder) / "research.db"
        export(raw)
        archive = raw.with_suffix(".xz")
        with raw.open("rb") as src, lzma.open(archive, "wb", preset=2) as dest:
            shutil.copyfileobj(src, dest, length=1024 * 1024)
        metadata = {"run": RUN, "sha256": sha256(archive.read_bytes()).hexdigest(), "bytes": archive.stat().st_size,
                    "database_bytes": raw.stat().st_size, "source_sha256": DIGESTS}
        archive.replace(DEST / "research.xz")
        (DEST / "manifest.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf8")
        print(metadata)
