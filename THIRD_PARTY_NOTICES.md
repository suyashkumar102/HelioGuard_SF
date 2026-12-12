# Third-party notices

Exact dependency versions for the dashboard are resolved by [package-lock.json](frontend/package-lock.json). The production build emits `frontend/dist/dependency-licenses.md` with its bundled dependency notices. Python requirements and optional data/test dependencies are declared in [pyproject.toml](pyproject.toml).

| Redistributed or consumed item | Source and applicable notice | Use |
| --- | --- | --- |
| CesiumJS 1.140.0 | CesiumJS contributors, Apache-2.0 and bundled third-party notices in the package and production license file. [Cesium source](https://github.com/CesiumGS/cesium) | Lazy replay daylight globe and local Cesium runtime assets. |
| React, Three.js and Zod | Package MIT notices and copyright attributions are included in the production license file. [Package lock](frontend/package-lock.json) | Dashboard rendering, original landing globe scene and API schema parsing. |
| Playwright Core 1.65.2 | Apache-2.0 with the package's `NOTICE` and `ThirdPartyNotices.txt`. [Playwright source](https://github.com/microsoft/playwright) | Development browser smoke test. |
| Replay Blue Marble texture | January 2004 Blue Marble Next Generation with topography and bathymetry, NASA Earth Observatory. Preserve the view credit and apply the source usage terms. [Image source](https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-topography-bathymetry/#january) · [NASA media guidance](https://www.nasa.gov/nasa-brand-center/images-and-media/) | Local 4096 × 2048 JPEG rendered as the Earth surface. |
| Solar system illustration | Procedural starfield, body colors, and gradients rendered locally. The model of Earth also uses the credited Blue Marble texture. | Landing scene illustration. |
| NOAA GOES and SWPC | NOAA NCEI science data, SWPC observations and Edited Event reports. The source and receipt metadata are preserved in the capture locks. [NOAA data product inventory](https://www.ncei.noaa.gov/cloud-access/space-weather-portal/overview?program=GOES-R) | Raw data and compiled evidence stay in the local data directories. |
| Research dependencies | NumPy (BSD and bundled notices), SciPy, scikit-learn and threadpoolctl (BSD), LightGBM, cftime and netCDF4-Python (MIT), XGBoost (Apache-2.0). The installed packages carry their respective notices. [Reference environment](configs/science/phase3-constraints.txt) | Optional local experiments and data preparation. The portable model contains fitted parameters in JSON. |
