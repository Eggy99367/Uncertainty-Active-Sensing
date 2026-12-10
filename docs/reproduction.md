# Installation, reproduction, and data guide

[Return to the project README](../README.md)

## Tested environment and requirements

- Development host: macOS, Python 3.13.9. Windows and Linux have not been verified.
- Firmware target: an ESP32 development board configured as `esp32dev`; the exact PCB revision was not recorded.
- Verified firmware tools: PlatformIO Core 6.2.0, Espressif32 8.0.0, Arduino-ESP32 3.3.12, ESP32Ping 1.7.0.
- Versions used in the reproduction check: NumPy 2.4.5, pandas 3.1.1, scikit-learn 1.9.1, Matplotlib 3.10.9, joblib 1.6.0, and pyserial 3.5. Dependency files specify compatible version ranges rather than a fully locked environment.
- Python dependencies: [`host/requirements.txt`](../host/requirements.txt); analysis environment: [`host/requirements-notebook.txt`](../host/requirements-notebook.txt).
- Use a laptop or desktop; no GPU or paid service is needed.
- Analysis can be inspected from saved traces without a device. Physical capture requires the hardware and local Wi-Fi configuration described below.
- Run terminal commands from the repository root. The commands use the tested macOS shell environment.


## Reproduce results without hardware

### Install the analysis environment

- Use Python 3.13.9 on macOS, the tested development environment. Other operating systems are not verified.
- Clone the repository and enter its root directory:

```bash
git clone https://github.com/Eggy99367/Uncertainty-Active-Sensing.git
cd Uncertainty-Active-Sensing
```

- Create environment and install dependencies.

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r host/requirements-notebook.txt
python3 -m ipykernel install --sys-prefix --name uas --display-name "UAS (.venv)"
```

- Open the analysis notebook:

```bash
python3 -m jupyterlab notebooks/project_figures.ipynb
```

- Select **UAS (.venv)** as the kernel and run all cells from top to bottom. In a new terminal, reactivate the environment with `source .venv/bin/activate`.
- Setup smoke test: `python3 host/run_sensing.py --help`. It should list `collect`, `prepare`, `train`, `build`, and `upload`.

### Expected outputs

- Run All uses local recordings when available and otherwise reads [`evidence.zip`](../results/final/evidence.zip).
- It does not collect data, retrain models, rebuild the archive, or upload firmware.
- Expected result: **17 figure previews** and the formal comparison tables, verified in an isolated source snapshot without local recordings or saved model-result directories.
- Generated files go to `results/notebook/`; formal comparison exports go to `results/notebook/final/`.
- Expected runtime: 10-30 seconds after dependencies are installed.
- Figures are exported as PNG, PDF, and SVG, with elapsed-time labels.
- The figures cover recognition/power comparisons, class breakdowns, confusion matrices, communication recovery, saved-model evaluation, and clearly labeled historical signals.

| Main result | Notebook section and configuration | Packaged input | Published output |
| --- | --- | --- | --- |
| Physical accuracy, power, energy, and duty cycle | Final report comparison; 5-s trim, 2-s windows, matched scheduled workload | Three sessions of predictions, phases, power, and metadata | [`measured_comparison.csv`](../results/final/measured_comparison.csv) |
| Class and round breakdowns | Final report comparison; pending outputs count as errors | Fully labeled prediction windows | [`per_state_results.csv`](../results/final/per_state_results.csv), [`per_round_results.csv`](../results/final/per_round_results.csv) |
| Pending-output treatment | Measured-session analysis implementation; `FINAL_SOURCES` | Prediction source and scheduled labels | [`evaluated_predictions.csv`](../results/final/evaluated_predictions.csv) |
| Offline test classification | Saved model evaluation figures; frozen 403-window test split | Saved held-out predictions | [`offline_test_results.csv`](../results/final/offline_test_results.csv) |
| Radar communication recovery | Final report comparison; 10-s OFF / 20-s ON, power-event reference | Successful cycle reports and UART traces | [`hardware_cycles.csv`](../results/final/hardware_cycles.csv), [`hardware_frame_audit.json`](../results/final/hardware_frame_audit.json) |
| Input provenance and integrity | Final report comparison; archive/member SHA-256 checks | Every selected archive member | [`evidence_manifest.json`](../results/final/evidence_manifest.json) |

## Hardware and wiring

Follow the diagram for the ESP32, LD2450, low-trigger relay, 2N2222A, INA226 (R100 shunt), and optional indicator LEDs. Physical capture also requires a Wi-Fi access point.

![Complete system wiring](../assets/wiring.png)

- Disconnect power before changing wiring. Use the verified 5 V VIN rail shown in the diagram, connect all grounds together, and confirm the transistor pinout.
- INA226 logic VCC uses 3.3 V.
- The configured I2C address is `0x44`.
- **Measurement boundary:** radar and relay branch only, including relay idle and energized consumption. ESP32, LEDs, and INA226 logic-supply power are excluded; these results do not measure whole-system power.

## Fix sensor placement and define the layout

- Before collecting data, mount the radar securely beside the bed, facing the intended sensing area. Keep its height and angle fixed.
- Fix the ESP32 and Wi-Fi access point positions as well. Keep the room arrangement unchanged across training, validation, test, and policy comparisons.
- Choose a layout ID for this physical arrangement, such as `my_room_v1`. Use it consistently in collection, preparation, and training. `--layout-id` groups data and output paths.
- The supplied model was trained for `room_roi300_v1` with ROI `(X_MIN, X_MAX, Y_MIN, Y_MAX) = (-1000, 1000, 300, 2100)` mm.

![Radar mounting orientation](../assets/radar-facing.png)

### Quick estimate on the ROI from the bed position

- Use a tape measure to estimate the bed area relative to the radar. Treat the radar as the origin: X is the lateral offset and Y is the forward distance along its facing direction.
- Keep the radar facing straight toward the bed. Estimate the left/right extent and the nearest/farthest extent of the intended sensing area along these axes; convert meters to millimeters.
- For example, an area extending 1 m to either side of the centerline and from 0.3 m to 2.1 m forward gives `(X_MIN, X_MAX, Y_MIN, Y_MAX) = (-1000, 1000, 300, 2100)`. Use your own bed position to estimate these bounds.
- Set `ROI` in [`host/sensing_config.py`](../host/sensing_config.py) and the matching four `Roi*` constants in [`firmware/include/SensingFeatureConfig.h`](../firmware/include/SensingFeatureConfig.h).

## Build and run the device

### Configure and upload

- Use the verified toolchain: PlatformIO Core 6.2.0, Espressif32 platform 8.0.0, Arduino-ESP32 3.3.12, and ESP32Ping 1.7.0.
- Platform and library versions are specified in [`platformio.ini`](../firmware/platformio.ini). PlatformIO downloads its toolchain on the first build.
- Install PlatformIO and create the local Wi-Fi configuration:

```bash
python3 -m pip install platformio==6.2.0
cp firmware/include/WifiCredentials.example.h firmware/include/WifiCredentials.h
```

- Use the `.venv` and dependencies installed above for all remaining commands. If skipping Notebook analysis, first create/activate that environment and install `host/requirements.txt`.
- Edit `WifiCredentials.h` with a 2.4 GHz Wi-Fi SSID and password. The firmware pings the connected access point's gateway to generate traffic for CSI; the network must allow those ping responses. Keep this ignored credentials file local.
- Close other serial monitors and capture programs before uploading or collecting.

- Build and upload:

```bash
python3 host/run_sensing.py build -e esp32dev
python3 host/run_sensing.py upload -e esp32dev
python3 -m serial.tools.list_ports
```

- Replace `/dev/cu.usbserial-0001` in subsequent commands with the port reported on your computer.
- Serial telemetry uses 921600 baud.
- Radar UART uses 256000 baud.

### Check sensor readiness before a full collection

- Run a 30-second COLLECT smoke test after uploading. Replace the example serial port with your device's port:

```bash
python3 host/run_sensing.py collect \
  --layout-id my_room_v1 \
  --mode COLLECT --split evaluation --rounds 0 --duration 30 \
  --relay-installed --ina226 --power-scope radar_relay_branch \
  --port /dev/cu.usbserial-0001
```

- Expected output: an `Output:` directory followed by `Saved:` on completion. Its `session.json` should have `status: completed`; `device_features.csv` should contain CSI and radar sample counts, and `power.csv` should contain valid samples. This unlabeled smoke test is excluded from train/validation/test preparation.
- If `Sensor streams did not become ready` appears, fix Wi-Fi/CSI traffic or radar power/UART before continuing. `ERROR,INA,NOT_FOUND` requires checking INA226 logic power, common ground, SDA/SCL, and address.
- A changed ROI can make the shipped model incompatible. COLLECT still works; train and upload matching local models before using FUSION or DYNAMIC.

## Collect and train for a new environment

The included model was trained in the original room, so you'll need new data to train a model that works in the new environment.

### New training data

- Keep sensor placement and ROI fixed. Use your chosen layout ID consistently; the commands below use `my_room_v1`.
- Capture separate training, validation, and test sessions. Follow the printed preparation/recording prompts: leave the sensing area for EMPTY, sit for SITTING, and lie down for LYING. Complete the move during the 15-second preparation interval and maintain the requested state throughout each 30-second recording:

```bash
python3 host/run_sensing.py collect --layout-id my_room_v1 --mode COLLECT --split train --rounds 10 --relay-installed --port /dev/cu.usbserial-0001
python3 host/run_sensing.py collect --layout-id my_room_v1 --mode COLLECT --split validation --rounds 10 --relay-installed --port /dev/cu.usbserial-0001
python3 host/run_sensing.py collect --layout-id my_room_v1 --mode COLLECT --split test --rounds 10 --relay-installed --port /dev/cu.usbserial-0001
```

- Prepare the collected sessions:

```bash
python3 host/run_sensing.py prepare --layout-id my_room_v1
```

- Allow approximately 22.5 minutes for each ten-round session with the default schedule.
- Preparation reconstructs two-second windows, checks recorded device features, and rejects unusable windows.
- Preparation searches `experiment_results/` by default for completed captures with the chosen layout ID and each split. Move unwanted repeats outside that directory before preparing. If using a custom `--data-root`, pass it consistently to both `collect` and `prepare`.
- Expected output: `host/features/my_room_v1/windows_2s.csv` and `dataset.json`. Check usable-window counts for all three states in every split. Preparation rejects an existing output directory; use a new layout ID for a separate experiment or move the old generated directory aside before regenerating.

### Train and upload your local models

- Install a host C++11 compiler named `g++` for exported-model verification. On macOS, install Xcode Command Line Tools with `xcode-select --install` if needed, then confirm `g++ --version` succeeds.
- Train using the prepared local data:

```bash
python3 host/run_sensing.py train --layout-id my_room_v1 --request-budget 0.2 --evaluate-test
```

- Inspect the printed test metrics and saved results in `host/results/my_room_v1/`. Outputs include `standalone_metrics.csv`, `embedded_config.json`, model bundles, and C++ headers. The command also installs the headers in `firmware/include/generated/`.
- The trainer rejects an existing output directory. Preserve previous results elsewhere before rerunning; changing only a capture filename does not change the training output path.
- Build and upload again so the ESP32 runs your newly trained models:

```bash
python3 host/run_sensing.py build -e esp32dev
python3 host/run_sensing.py upload -e esp32dev
```

- Allow up to few minutes for training.
- `--request-budget` selects an offline confidence threshold; it does not cap physical radar ON time or energy.
- Runtime policy settings are in [`DynamicConfig.h`](../firmware/include/DynamicConfig.h).

## Evaluate your trained system

### Start Dynamic mode

- Continue only after collecting local data, training, and uploading your local models as described above. Keep the same layout and ROI.
- Start a three-minute Dynamic capture:

```bash
python3 host/run_sensing.py collect \
  --layout-id my_room_v1 \
  --mode DYNAMIC \
  --split evaluation \
  --rounds 0 \
  --duration 180 \
  --relay-installed \
  --ina226 \
  --power-scope radar_relay_branch \
  --port /dev/cu.usbserial-0001
```

- Observe the model outputs on the LEDs while telemetry is recorded.
- A continuous capture without manual labels is a demonstration, not a labeled accuracy evaluation.

### Run a scheduled comparison

- Keep the subject, sensor arrangement, positions, and schedule the same for both modes.
- Record the Always On baseline using FUSION mode:

```bash
python3 host/run_sensing.py collect \
  --layout-id my_room_v1 \
  --mode FUSION \
  --split evaluation \
  --rounds 3 \
  --prep 15 \
  --record 30 \
  --relay-installed \
  --ina226 \
  --power-scope radar_relay_branch \
  --port /dev/cu.usbserial-0001
```

- Repeat the command with `--mode DYNAMIC`.
- Allow approximately 405 seconds per run: three rounds of EMPTY, SITTING, and LYING, each with 15 seconds of preparation and 30 seconds of observation.
- Find each run's unique directory under `experiment_results/`.
- Open the Notebook, replace `SESSION_PATHS` with the two new session directories, and run the setup and measured-session analysis cells through the comparison/power-plot section. Inspect the displayed metrics and power coverage.
- Later final-report cells still reproduce the bundled original experiments from `evidence.zip`; changing `SESSION_PATHS` does not replace those published-result inputs. New-room results are a new physical experiment and are not expected to match the original accuracy or power numbers.

## Optional: retrain from the supplied feature table

- This is an offline reproduction of the original-room experiment, not adaptation to a new room. Use a separate clean copy with the original ROI and feature version; do not combine this table with modified ROI settings from the new-environment workflow.
- Use the installed Python dependencies and `g++` compiler described above. The output directory must not already exist.

- Extract the prepared windows without unpacking all evidence:

```bash
python3 - <<'PY'
from pathlib import Path
from zipfile import ZipFile

name = "host/features/room_roi300_v1/windows_2s.csv"
destination = Path(name)
destination.parent.mkdir(parents=True, exist_ok=True)
with ZipFile("results/final/evidence.zip") as archive:
    destination.write_bytes(archive.read(name))
PY
```

- Train and evaluate using a new output directory:

```bash
python3 host/train_embedded_models.py \
  --windows host/features/room_roi300_v1/windows_2s.csv \
  --output host/results/reproduced_room_roi300_v1 \
  --request-budget 0.2 \
  --evaluate-test
```

- Offline reproduction ends with the saved model results; hardware upload is optional. Expected standalone test accuracy is approximately 56.6% CSI and 91.8% fusion, with matching C++/Python class predictions on 409 validation windows. Exact reproducibility also depends on dependency versions.
- Only if using the original ROI and matching firmware configuration, install these reproduced headers and rebuild/upload. This replaces any locally trained headers:

```bash
python3 host/train_embedded_models.py \
  --output host/results/reproduced_room_roi300_v1 \
  --install-only \
  --install-firmware firmware
python3 host/run_sensing.py build -e esp32dev
python3 host/run_sensing.py upload -e esp32dev
```

## Data provenance, formats, and splits

- Source: project-recorded CSI, LD2450 target reports, and INA226 branch telemetry from the fixed experimental room. Historical and final experiments are identified separately in the Notebook.
- Labels: EMPTY, SITTING, and LYING are scheduled experimental states; transition and unknown intervals are excluded from labeled-window scoring. Scheduled transitions are not instrumented physical movement timestamps.
- Raw inputs: serial telemetry and selected successful hardware-check traces. Full raw CSI/IQ recordings remain local and are omitted from the package for size.
- Processed inputs: two-second feature windows and saved model predictions. CSI processing discards the invalid four-byte prefix when indicated; radar features use complete frames and the configured ROI.
- Final-model features: eight CSI and nine radar features, ROI `(-1000, 1000, 300, 2100)` mm, feature version `csi4b_device2s_roi300_v2`.
- Split policy: separate capture sessions for training, validation, and test, with 407, 409, and 403 usable windows. Candidate selection uses validation only; model fitting uses training only. Random seed: 42.
- Final physical comparison: one session per policy, three rounds per session, 15-second preparation and 30-second observation per state, approximately 405 seconds total.
- Analysis settings: trim five seconds from each end of the whole session; score only complete two-second windows contained within a labeled phase. Pending outputs count as errors.
- Archive inputs retain original filenames, timestamps, and source metadata. Their hashes are recorded in `evidence_manifest.json`.
- Generated results are stored in `results/final/`; rerunning the Notebook writes to ignored `results/notebook/` rather than overwriting published results.

| Record | Format and units |
| --- | --- |
| `session.json` | Capture configuration, schedule, model ID, measurement scope, and status |
| `predictions.csv` | Predicted state, probabilities, output source, and device times in ms |
| `phase_events.csv`, `annotations.csv` | Scheduled phases and optional manual marks, elapsed time in s |
| `power.csv` | Voltage in V, current in A, power in W, energy in J; validity/clipping flags |
| `device_features.csv` | Window counts and the 17 model features; position/distance in mm, speed in cm/s, RSSI in dBm |
| `hardware_packets.csv` | Received UART lines and phase metadata; used to audit complete frames and power events |
| `windows_2s.csv` | Prepared features, labels, quality flags, and train/validation/test assignments |

- No external data download is needed for the supplied results: all 39 selected inputs are in `results/final/evidence.zip`.
- Physical acquisition requires local Wi-Fi credentials, stored only in the ignored `WifiCredentials.h`.

## Reproduction scope and verification

- The current Notebook was executed top to bottom in an isolated source snapshot without `experiment_results/` or saved `host/results/` data, using installed/cached dependencies. It produced 17 image previews; all seven CSVs shared with the published final tables matched within numerical tolerance.
- Retraining from the packaged feature table completed successfully. Both exported models matched Python class predictions on 409 validation windows, and standalone test accuracy reproduced 56.6% CSI and 91.8% fusion.
- Installing the reproduced model headers and compiling the firmware also succeeded in the isolated snapshot using cached PlatformIO tools (48,144 bytes RAM; 1,020,732 bytes flash).
- Dependency download/installation from an empty machine, physical recollection, and USB flashing were not repeated in this documentation check. The device workflow was checked against the implemented CLI and prior experimental setup. Windows and Linux remain unverified.
- The packaged data supports model retraining and recomputing reported analyses. Full raw CSI/IQ recordings are omitted, so the complete raw-to-feature pipeline cannot be rerun for the original sessions from this package; new raw recordings require the physical collection workflow.
