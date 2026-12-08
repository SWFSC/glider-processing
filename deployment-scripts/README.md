# Glider Deployment Processing Guide

This guide explains how to process a glider deployment using the shared
[process_glider.py](./process_glider.py) runner and a per-deployment YAML
configuration file. You do **not** need to edit `process_glider.py` for normal
deployments.

## Overview

A deployment run consists of up to two files in your year folder (for example,
`deployment-scripts/2026/`):

1. **A configuration file (required):** A `.yaml` file copied from
   [glider-YYYYmmdd-template.yaml](./glider-YYYYmmdd-template.yaml) that tells
   the workflow which deployment to process, how to process it, and which
   steps to run.
2. **An adjustments file (optional):** A `.py` file copied from
   [glider-YYYYmmdd-adjustments.py](./glider-YYYYmmdd-adjustments.py), needed
   only when a deployment requires manual data cleanup (such as removing bad GPS
   points or fixing profile numbers).

---

## Step-by-Step Workflow

### 1. Create Your Deployment Config

1. Copy [glider-YYYYmmdd-template.yaml](./glider-YYYYmmdd-template.yaml) into
   the appropriate year folder (for example,
   `deployment-scripts/2026/amlr08-20260321.yaml`).
2. Fill in `deployment_name` and `mode`, and adjust any other settings (see the
   [Configuration Reference](#configuration-reference) below).
3. Under `steps`, uncomment the steps you want to run, in the order you want
   them to run.

Example config:

```yaml
deployment_name: "amlr08-20260321"
mode: "rt"
write_nc: true
sci_use_m_depth: false
prof_args: {}
adjustments_file: null
region: "standard"
steps:
  - generate_timeseries
  - run_qartod
  - generate_gridded
  - generate_plots
```

### 2. Run the Workflow

Set `GLIDER_CONFIG_PATH` to your YAML file and run
[process_glider.py](./process_glider.py):

```bash
export GLIDER_CONFIG_PATH=deployment-scripts/2026/amlr08-20260321-delayed.yaml
python deployment-scripts/process_glider.py
```

On Windows PowerShell:

```powershell
$env:GLIDER_CONFIG_PATH = "deployment-scripts\2026\amlr08-20260321-delayed.yaml"
python deployment-scripts\process_glider.py
```

When the run starts, the console prints the path to the `.log` file written to
the mounted logs bucket (named `<your-config-name>.log`).

---

## Configuration Reference

| Field | Type / Values | Default | Description |
| --- | --- | --- | --- |
| `deployment_name` | Non-empty string | *(required)* | Deployment ID, such as `"amlr08-20220513"`. |
| `mode` | `"rt"` (only) | `"rt"` | Currently only supports near-real-time processing. |
| `write_nc` | `true` or `false` | `true` | Whether to write NetCDF output files. Set `false` for dry runs or to re-run downstream products (such as plots) using existing files. |
| `sci_use_m_depth` | `true` or `false` | `false` | Whether to use `m_depth` instead of CTD-calculated depth for science data. |
| `prof_args` | Mapping (`{}`) | `{}` | Optional named settings passed to profile detection. |
| `adjustments_file` | File path or `null` | `null` | Optional path to a deployment adjustments `.py` file (resolved relative to the `.yaml` file if not absolute). |
| `region` | `"standard"` or `"antarctic"` | `"standard"` | Selects plotting defaults (ETOPO bathymetry for `"standard"`, 11x8.5 page sizing for `"antarctic"`). |
| `steps` | List of step names | `["generate_timeseries"]` | Ordered list of processing steps to execute. |

---

## Available Steps

Steps run in the exact order listed under `steps` in your `.yaml` file.

| Step Name | What It Does | When to Include |
| --- | --- | --- |
| `sync_sfmc` | Syncs near-real-time files from SFMC to GCP. | When `write_nc` is `true`. |
| `generate_timeseries` | Builds raw, engineering, and science timeseries NetCDF files. | Standard first step for processing deployment data. |
| `correct_flbbcd_cdom` | Recalculates FLBBCD values and corrects CDOM. | Only when sensor corrections are needed (`write_nc: true`). |
| `adjust_datasets` | Runs your custom `adjustments_file`, if configured. | After reviewing timeseries outputs, when manual edits are needed. |
| `run_qartod` | Runs QARTOD quality-control checks and writes QC flags to the science NetCDF. | After `generate_timeseries` (and any adjustments) when `write_nc` is `true`. |
| `generate_gridded` | Generates gridded NetCDF files from the science timeseries. | When gridded outputs are needed (required before plotting). |
| `run_active_acoustics` | Generates active acoustics ancillary products. | Deployments with active acoustics data. |
| `run_imagery` | Mounts imagery metadata and builds imagery timeseries products. | Deployments with camera/imagery data. |
| `generate_plots` | Generates standard or Antarctic deployment plots. | After timeseries and gridded files exist. |
| `export_ngdac_profiles` | Creates IOOS NGDAC profile NetCDFs. | When preparing profile files for IOOS NGDAC submission. |

> **Tip:** To re-run only a later step (for example, `generate_plots`) without
> regenerating NetCDF files, set `write_nc: false` or list only `generate_plots`
> in `steps`.

---

## Optional: Making Manual Dataset Adjustments

Use this only when visual review shows bad data that automated checks do not
catch (such as bad GPS coordinates, bad CTD windows, or incorrect profile
indices):

1. Copy [glider-YYYYmmdd-adjustments.py](./glider-YYYYmmdd-adjustments.py) into
   the same folder as your `.yaml` file (for example,
   `amlr08-20260321-adjustments.py`).
2. Uncomment and edit the example sections you need inside `adjust_datasets`.
   - If you **only** mask bad values (Examples 1–2) and do **not** change
     `profile_index`, also uncomment **Example 3** (`tssci.to_netcdf(...)`) so
     your changes are saved to disk.
   - If you **do** adjust `profile_index` (Example 4), `complete_profile_correction()`
     saves all three files for you—leave Example 3 commented out.
3. Reference the file in your `.yaml` config and include `adjust_datasets` in
   `steps`:

```yaml
adjustments_file: "amlr08-20260321-adjustments.py"
steps:
  - generate_timeseries
  - adjust_datasets
  - run_qartod
  - generate_gridded
```

---

## Troubleshooting

- **`No config path provided`:** Set `GLIDER_CONFIG_PATH` before running
  `python deployment-scripts/process_glider.py`.
- **`deployment_name must be a non-empty string`:** Check that `deployment_name`
  in your `.yaml` file is not blank.
- **`Unknown pipeline steps`:** Check the spelling of every entry under `steps`
  against the [Available Steps](#available-steps) table.
- **`Adjustments file not found`:** Verify `adjustments_file` matches the exact
  filename in the same directory as your `.yaml` file (or provide a full path).
