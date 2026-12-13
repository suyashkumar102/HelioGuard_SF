"""Quality screening shared by GOES-18 operational XRS research and uploads."""

import numpy as np


def screened_bands(dataset):
    electron = dataset["electron_correction_flag"][:].filled(65535)
    bands = []
    for band, significant in (("xrsa", 8), ("xrsb", 16)):
        variable = dataset[band + "_flux"]
        if variable.units != "W/m2":
            raise ValueError("Unexpected irradiance units")
        flux = variable[:].filled(np.nan).astype(np.float64)
        # Reject flagged minutes, bad corrections, and significant contamination in this band.
        usable = (dataset[band + "_flag"][:].filled(255) == 0) & ((electron & (7 | significant)) == 0)
        bands.append(np.where(usable & np.isfinite(flux) & (flux > 0), flux, np.nan))
    return tuple(bands)
