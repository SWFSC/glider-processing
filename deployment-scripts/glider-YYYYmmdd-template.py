import importlib.util
import logging
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from functools import reduce
from pathlib import Path
from typing import Any, Literal

import yaml

# import esdglider.profiles as prof
# import numpy as np
import xarray as xr
from esdglider import aa, defaults, gcp, imagery, paths, plots, qartod
from esdglider.slocum import pipeline, rt

logger = logging.getLogger(__name__)

@dataclass(frozen=True)
class DeploymentConfig:
    """Configuration for a glider deployment processing run.

    Attributes:
        deployment_name: Unique identifier for the deployment
            (for example, ``"amlr08-20220513"``).
        mode: Processing mode, either ``"delayed"`` or ``"rt"``.
        write_nc: Whether to write output NetCDF files.
        sci_use_m_depth: Whether to use ``m_depth`` for science depth.
        prof_args: Optional keyword arguments passed to profile-finding
            functions.
        adjustments_file: Optional path to a deployment-specific adjustments
            Python file.
        region: Plotting region, either ``"standard"`` or ``"antarctic"``.
        steps: Ordered list of pipeline step names to execute.
    """

    deployment_name: str
    mode: Literal["delayed", "rt"] = "delayed"
    write_nc: bool = True
    sci_use_m_depth: bool = False
    prof_args: dict[str, Any] = field(default_factory=dict)
    adjustments_file: str | None = None
    region: Literal["standard", "antarctic"] = "standard"
    steps: list[str] = field(default_factory=lambda: ["generate_timeseries"])

    def __post_init__(self) -> None:
        if not self.deployment_name.strip():
            raise ValueError("deployment_name must be a non-empty string")
        if self.mode not in ("delayed", "rt"):
            raise ValueError(f"mode must be 'delayed' or 'rt', got {self.mode!r}")
        if self.region not in ("standard", "antarctic"):
            raise ValueError(
                f"region must be 'standard' or 'antarctic', got {self.region!r}"
            )


@dataclass(frozen=True)
class PipelineState:
    """Immutable state threaded through pipeline step functions.

    Attributes:
        config: Validated deployment configuration.
        home_path: Base home directory for local paths and mounts.
        file_info: File metadata returned by ``paths.get_file_info``.
        glider_paths: Resolved deployment paths from ``paths.get_path_glider``.
        outname_dict: Mapping of output dataset keys to file paths.
    """

    config: DeploymentConfig
    home_path: Path
    file_info: Any
    glider_paths: dict[str, Any]
    outname_dict: dict[str, Any] = field(default_factory=dict)


Step = Callable[[PipelineState], PipelineState]


def load_config(config_path: Path) -> DeploymentConfig:
    """Load deployment configuration from a YAML file.

    Args:
        config_path: Path to the YAML configuration file.

    Returns:
        Validated ``DeploymentConfig`` instance.

    Raises:
        ValueError: If the YAML root is not a mapping.
    """
    with config_path.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    if not isinstance(raw, dict):
        raise ValueError(
            f"Expected YAML mapping in {config_path}, got {type(raw).__name__}"
        )
    # Drop None for fields with non-None defaults (e.g. empty YAML keys)
    cleaned: dict[str, Any] = {
        k: v
        for k, v in raw.items()
        if v is not None or k == "adjustments_file"
    }
    return DeploymentConfig(**cleaned)


def setup_logging(config_path: Path, mnt_path: Path) -> Any:
    """Mount the logs bucket and configure file logging.

    Args:
        config_path: Path to the deployment YAML configuration file.
        mnt_path: Base local mount directory for GCS buckets.

    Returns:
        File metadata returned by ``paths.get_file_info``.
    """
    logs_bucket_name = defaults.BUCKET_LOGS
    logs_path = mnt_path / logs_bucket_name
    file_info, log_file_name = paths.get_file_info(config_path)

    gcp.gcs_mount_bucket(logs_bucket_name, logs_path, ro=False)
    logging.basicConfig(
        filename=logs_path / log_file_name,
        filemode="w",
        format=(
            "%(name)s:%(asctime)s:%(levelname)s:%(message)s "
            "[line %(lineno)d]"
        ),
        level=logging.INFO,
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    logging.captureWarnings(True)
    logger.info("Beginning scheduled processing for %s", file_info)
    print(f"Writing logs to {logs_path / log_file_name}")
    return file_info


def generate_timeseries(state: PipelineState) -> PipelineState:
    """Generate timeseries NetCDF files and merge their paths into state.

    Args:
        state: Current immutable pipeline state.

    Returns:
        Updated ``PipelineState`` with timeseries output paths merged into
        ``outname_dict``.
    """
    logger.info("Generating timeseries netCDF files---------------------")
    outname_dict_ts = pipeline.generate_timeseries(
        deployment_name=state.config.deployment_name,
        mode=state.config.mode,
        glider_paths=state.glider_paths,
        write_raw=state.config.write_nc,
        write_eng=state.config.write_nc,
        write_sci=state.config.write_nc,
        sci_use_m_depth=state.config.sci_use_m_depth,
        file_info=state.file_info,
        prof_args=state.config.prof_args,
    )
    return replace(state, outname_dict=state.outname_dict | outname_dict_ts)


def sync_sfmc(state: PipelineState) -> PipelineState:
    """Rsync near-real-time files from SFMC to GCP when in ``rt`` mode.

    Args:
        state: Current immutable pipeline state.

    Returns:
        Unchanged ``PipelineState``.
    """
    if state.config.write_nc and state.config.mode == "rt":
        logger.info("Rsyncing nrt files from SFMC to GCP---------------------")
        rt.sync_sfmc_deployment(
            deployment_name=state.config.deployment_name,
            bucket_name=defaults.BUCKET_DATA_IN,
            sfmc_path=str(state.home_path / "sfmc"),
            cache_path=state.glider_paths["cacdir"],
        )
    return state


def correct_flbbcd_cdom(state: PipelineState) -> PipelineState:
    """Recalculate flbbcd values and correct CDOM in raw/science files.

    Args:
        state: Current immutable pipeline state.

    Returns:
        Unchanged ``PipelineState``.
    """
    if state.config.write_nc:
        logger.info("Correcting data---------------------")
        pipeline.correct_flbbcd_raw_sci(glider_paths=state.glider_paths)
        pipeline.correct_cdom_raw_sci(glider_paths=state.glider_paths)
    return state


def adjust_datasets(state: PipelineState) -> PipelineState:
    """Run deployment-specific dataset adjustments if configured.

    Loads ``adjust_datasets(state)`` from ``state.config.adjustments_file``
    (resolved relative to this script's directory if not absolute). Returns
    ``state`` unchanged when ``adjustments_file`` is ``None``.

    Args:
        state: Current immutable pipeline state.

    Returns:
        Updated or unchanged ``PipelineState``.
    """
    if not state.config.adjustments_file:
        return state

    adj_path = Path(state.config.adjustments_file)
    if not adj_path.is_absolute():
        adj_path = Path(__file__).parent / adj_path
    if not adj_path.exists():
        raise FileNotFoundError(f"Adjustments file not found: {adj_path}")

    spec = importlib.util.spec_from_file_location("deployment_adjustments", adj_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load adjustments module from {adj_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.adjust_datasets(state)


def run_qartod(state: PipelineState) -> PipelineState:
    """Run QARTOD quality-control tests on the science timeseries NetCDF.

    Args:
        state: Current immutable pipeline state.

    Returns:
        Unchanged ``PipelineState``.
    """
    if state.config.write_nc:
        logger.info("Generating qc flags---------------------")
        qartod.run_qartod_qc(
            input_file=state.outname_dict["outname_tssci"],
            output_file=state.outname_dict["outname_tssci"],
            overwrite_qc=True,
        )
    return state


def generate_gridded(state: PipelineState) -> PipelineState:
    """Generate gridded NetCDF files and merge their paths into state.

    Args:
        state: Current immutable pipeline state.

    Returns:
        Updated ``PipelineState`` with gridded output paths merged into
        ``outname_dict``.
    """
    logger.info("Generating gridded netCDF files---------------------")
    outname_dict_gr = pipeline.generate_gridded(
        glider_paths=state.glider_paths,
        write_gridded=state.config.write_nc,
    )
    return replace(state, outname_dict=state.outname_dict | outname_dict_gr)


def run_active_acoustics(state: PipelineState) -> PipelineState:
    """Generate active acoustics ancillary data products.

    Args:
        state: Current immutable pipeline state.

    Returns:
        Unchanged ``PipelineState``.
    """
    logger.info("Active acoustics---------------------")
    tssci = xr.load_dataset(state.outname_dict["outname_tssci"])
    aa_paths = paths.get_path_aa(
        state.config.deployment_name,
        state.config.mode,
        home_path=state.home_path,
    )
    aa.ancillary_echoview(tssci, aa_paths)
    return state


def run_imagery(state: PipelineState) -> PipelineState:
    """Generate imagery ancillary data products.

    Args:
        state: Current immutable pipeline state.

    Returns:
        Unchanged ``PipelineState``.
    """
    logger.info("Imagery---------------------")
    tssci = xr.load_dataset(state.outname_dict["outname_tssci"])
    img_paths = paths.get_path_imagery(
        state.config.deployment_name,
        home_path=state.home_path,
    )
    gcp.gcs_mount_bucket(
        defaults.BUCKET_IMAGERY_META, img_paths["imagery_meta_path"], ro=True
    )
    imagery.imagery_timeseries(tssci, img_paths)
    return state


def generate_plots(state: PipelineState) -> PipelineState:
    """Generate deployment plots for the configured region.

    Args:
        state: Current immutable pipeline state.

    Returns:
        Unchanged ``PipelineState``.
    """
    logger.info("Generating plots---------------------")
    if state.config.region == "antarctic":
        plots.esd_all_plots(
            state.outname_dict,
            crs="Mercator",
            base_path=state.glider_paths["plotdir"],
            figsize_x=11,
            figsize_y=8.5,
        )
    else:
        etopo_path = state.home_path / "ETOPO_2022_v1_15s_N45W135_erddap.nc"
        plots.esd_all_plots(
            state.outname_dict,
            crs="Mercator",
            base_path=state.glider_paths["plotdir"],
            bar_file=str(etopo_path),
        )
    return state


def export_ngdac_profiles(state: PipelineState) -> PipelineState:
    """Generate IOOS NGDAC profile NetCDF files and sync in ``rt`` mode.

    Args:
        state: Current immutable pipeline state.

    Returns:
        Unchanged ``PipelineState``.
    """
    if state.config.write_nc:
        logger.info("Generating profile netCDF files---------------------")
        pipeline.create_ngdac_profiles(
            inname=state.outname_dict["outname_tssci"],
            outdir=state.glider_paths["ngdacdir"],
            deploymentyaml=state.glider_paths["deploymentyaml"],
            force=True,
        )

        if state.config.mode == "rt":
            logger.info(
                "Syncing profile netCDF files to NGDAC---------------------"
            )
            pipeline.sync_to_ngdac(
                local_dir=state.glider_paths["ngdacdir"],
                dry_run=True,
            )
    return state


STEPS: dict[str, Step] = {
    "sync_sfmc": sync_sfmc,
    "generate_timeseries": generate_timeseries,
    "correct_flbbcd_cdom": correct_flbbcd_cdom,
    "adjust_datasets": adjust_datasets,
    "run_qartod": run_qartod,
    "generate_gridded": generate_gridded,
    "run_active_acoustics": run_active_acoustics,
    "run_imagery": run_imagery,
    "generate_plots": generate_plots,
    "export_ngdac_profiles": export_ngdac_profiles,
}


def run_pipeline(
    initial_state: PipelineState,
    step_names: Sequence[str],
) -> PipelineState:
    """Validate and execute the configured pipeline steps in order.

    Args:
        initial_state: Starting immutable pipeline state.
        step_names: Ordered sequence of step names from ``STEPS``.

    Returns:
        Final ``PipelineState`` after all steps have run.

    Raises:
        ValueError: If any requested step name is not in ``STEPS``.
    """
    unknown = [name for name in step_names if name not in STEPS]
    if unknown:
        raise ValueError(
            f"Unknown pipeline steps: {unknown}. Valid steps: {list(STEPS)}"
        )
    selected_steps = [STEPS[name] for name in step_names]
    return reduce(lambda state, step: step(state), selected_steps, initial_state)


def main(
    config_path: Path,
    home_path: Path = Path.home(),
) -> PipelineState:
    """Load configuration, mount buckets, and run the configured pipeline.

    Args:
        config_path: Path to the deployment YAML configuration file.
        home_path: Base home directory for local paths and mounts.

    Returns:
        Final ``PipelineState`` after pipeline execution.
    """
    config = load_config(config_path)
    mnt_path = home_path / "mnt-gcs"
    file_info = setup_logging(config_path, mnt_path)

    logger.info("Generating glider paths---------------------")
    glider_paths = paths.get_path_glider(
        deployment_name=config.deployment_name,
        mode=config.mode,
        home_path=home_path,
    )
    gcp.gcs_mount_bucket(
        defaults.BUCKET_DATA_IN, glider_paths["data_in_path"], ro=True
    )
    gcp.gcs_mount_bucket(
        defaults.BUCKET_DATA_OUT, glider_paths["data_out_path"], ro=False
    )

    default_outnames = {
        "outname_tsraw": glider_paths["tsrawpath"],
        "outname_tseng": glider_paths["tsengpath"],
        "outname_tssci": glider_paths["tsscipath"],
        **{
            f"outname_gr{i}m": glider_paths[f"gr{i}path"]
            for i in pipeline.BIN_SIZES
            if f"gr{i}path" in glider_paths
        },
    }
    initial_state = PipelineState(
        config=config,
        home_path=home_path,
        file_info=file_info,
        glider_paths=glider_paths,
        outname_dict=default_outnames,
    )
    final_state = run_pipeline(initial_state, config.steps)
    logger.info("Completed scheduled processing")
    return final_state


# -----------------------------------------------------------------------------
if __name__ == "__main__":
    cli_config = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path(__file__).with_suffix(".yaml")
    )
    main(cli_config)
