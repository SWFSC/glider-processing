"""Template for deployment-specific dataset adjustments after review.

Copy this file (for example, to ``glider-20260513-adjustments.py``), uncomment
and adapt the sections needed for your deployment, and reference it in your
deployment's YAML config via::

    adjustments_file: "glider-20260513-adjustments.py"
"""

import logging
from typing import Any

import numpy as np
import xarray as xr
from esdglider import utils
from esdglider.slocum import core, pipeline

logger = logging.getLogger(__name__)


def adjust_datasets(state: Any) -> Any:
    """Apply deployment-specific adjustments to timeseries NetCDF datasets.

    Args:
        state: Current immutable ``PipelineState`` containing ``config``,
            ``glider_paths``, and ``outname_dict``.

    Returns:
        Updated or unchanged ``PipelineState``.
    """
    if not state.config.write_nc:
        return state

    logger.info("Adjusting datasets, after review---------------------")
    outname_dict_ts = state.outname_dict
    glider_paths = state.glider_paths

    # -------------------------------------------------------------------------
    # Load datasets
    # tsraw = xr.load_dataset(outname_dict_ts["outname_tsraw"])
    # tseng = xr.load_dataset(outname_dict_ts["outname_tseng"])
    # tssci = xr.load_dataset(outname_dict_ts["outname_tssci"])

    # -------------------------------------------------------------------------
    # Example 1: Removal of bad lat/lons
    # logger.info("Removing bad lat/lons")
    # ll1_start = "2026-04-13 01:30:00"
    # ll1_stop = "2026-04-13 14:30:00"
    # bad_ll_slice = {"time": slice(ll1_start, ll1_stop)}
    # tseng["latitude"].loc[bad_ll_slice] = np.nan
    # tssci["latitude"].loc[bad_ll_slice] = np.nan
    # tseng["longitude"].loc[bad_ll_slice] = np.nan
    # tssci["longitude"].loc[bad_ll_slice] = np.nan
    # tssci.attrs["comment"] = utils.append_string(
    #     tssci.attrs["comment"],
    #     (
    #         "Removed bad latitude and longitude values in the time window "
    #         f"({ll1_start}, {ll1_stop})"
    #     ),
    # )

    # -------------------------------------------------------------------------
    # Example 2: Removing bad science values
    # logger.info("Removing bad science values")
    # t1_start, t1_stop = "2026-10-06 13:43:06", "2026-10-06 13:44:07"
    # bad_ctd_slice1 = {"time": slice(t1_start, t1_stop)}
    # for var in ["salinity", "conductivity", "density", "potential_density"]:
    #     tssci[var].loc[bad_ctd_slice1] = np.nan
    #
    # t2_start, t2_stop = "2026-10-07 21:17:56", "2026-10-07 21:41:02"
    # bad_ctd_slice2 = {"time": slice(t2_start, t2_stop)}
    # for var in ["salinity", "conductivity", "density", "potential_density"]:
    #     tssci[var].loc[bad_ctd_slice2] = np.nan
    #
    # tssci.attrs["comment"] = utils.append_string(
    #     tssci.attrs["comment"],
    #     (
    #         "Removed bad data for variables salinity, conductivity, "
    #         "density, and potential_density in the time windows "
    #         f"({t1_start}, {t1_stop}) and ({t2_start}, {t2_stop})"
    #     ),
    # )

    # -------------------------------------------------------------------------
    # Example 3: Write to NetCDF directly (if NOT running Example 4)
    # Use this when you only masked bad lat/lon or science values (Examples 1-2)
    # and do not need profile_index correction. If you run Example 4 below,
    # complete_profile_correction() saves tsraw, tseng, and tssci for you.
    # tssci.to_netcdf(
    #     outname_dict_ts["outname_tssci"],
    #     encoding={"time": core.TIME_ENCODING},
    # )

    # -------------------------------------------------------------------------
    # Example 4: Adjust profile_index and complete profile correction
    # logger.info("Correcting profile_indices")
    # tsraw["profile_index"].loc[{"time": "2024-11-13 15:14:59"}] = 590.5
    # tsraw["profile_index"].loc[
    #     {"time": slice("2026-02-01 09:05", "2026-02-01 09:16:10")}
    # ] = 397
    #
    # pipeline.complete_profile_correction(
    #     tsraw=tsraw,
    #     tseng=tseng,
    #     tssci=tssci,
    #     glider_paths=glider_paths,
    # )

    return state
