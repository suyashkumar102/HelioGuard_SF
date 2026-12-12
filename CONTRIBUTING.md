# Contributing to HelioGuard

Use the [local development instructions](README.md#local-development) to install the editable package and run the smoke tests. Run `python -m pytest` with the virtual environment's interpreter before sharing API or settings changes.

## Working areas

| Area | Integration point |
| --- | --- |
| [Python package](src/helioguard/) | Shared settings and preliminary locations for scientific components |
| [HTTP API](src/helioguard/api.py) | Liveness, project metadata, and component status |
| [Frontend](frontend/README.md) | API responses and the provisional UI integration path |
| [Tests](tests/) | Application and configuration smoke tests |
| [Project docs](docs/) | Scope, research decisions, experiment records, and references |

Keep scientific processing in the Python package and HTTP concerns in the API module. Use the information and status responses as the initial shared contract with the frontend. Agree on observation and forecast fields when the first scientific integration needs them. Use UTC for issue and observation times, and represent an unavailable forecast separately from a valid probability of zero.

For local files, use `data/raw/` for downloads, `data/interim/` for intermediate datasets, `data/processed/` for derived data, `artifacts/` for model bundles, and `experiments/outputs/` for generated run outputs. Git ignores these paths and local `.env` files.

Coordinate interface changes with the affected contributors. Record research-dependent choices and supporting evidence in the [decision records](docs/decisions/README.md) or the [experiment log](docs/EXPERIMENT_LOG.md). Review reuse terms and record adopted materials in [third-party notices](THIRD_PARTY_NOTICES.md).
