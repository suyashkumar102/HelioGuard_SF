"""Validate pinned experimental live inputs without contacting a provider."""

import argparse
import json
from pathlib import Path

from helioguard.models.live_transfer import load_experimental_bundle


def check(parent: Path, parent_sha256: str, evidence: Path, evidence_sha256: str) -> dict:
    """Return the validated runtime identity or raise a safe validation error."""
    bundle = load_experimental_bundle(
        parent,
        parent_sha256=parent_sha256,
        evidence_path=evidence,
        evidence_sha256=evidence_sha256,
    )
    return {
        "availability": "available",
        "bundle_id": bundle.bundle_id,
        "source": list(bundle.source or ()),
        "feature_schema_id": bundle.feature_schema_id,
        "quality_policy_id": bundle.quality_policy_id,
        "compatibility_sha256": bundle.compatibility_sha256,
        "compatible_from_utc": bundle.compatible_from_utc.isoformat() if bundle.compatible_from_utc else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--bundle-sha256", required=True)
    parser.add_argument("--experimental-compatibility", type=Path, required=True)
    parser.add_argument("--compatibility-sha256", required=True)
    args = parser.parse_args()
    try:
        result = check(args.bundle, args.bundle_sha256, args.experimental_compatibility, args.compatibility_sha256)
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError) as error:
        print(json.dumps({"availability": "unavailable", "reason": "incompatible_live_inputs", "detail": str(error)}))
        raise SystemExit(1) from error
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
