# Reproduction guide

[Return to the project README](../README.md)

## Tested environment and requirements

Use macOS with Python 3.13.9 and run commands from the repository root. Windows and Linux have not been verified. Saved-data analysis needs no hardware, credentials, GPU, paid service, or external dataset download.

## Reproduce results without hardware

Clone the project, install the dependencies, and register the Notebook kernel:

```bash
git clone https://github.com/Eggy99367/Uncertainty-Active-Sensing.git
cd Uncertainty-Active-Sensing
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r host/requirements-notebook.txt
python3 -m ipykernel install --sys-prefix --name uas --display-name "UAS (.venv)"
python3 -m jupyterlab notebooks/project_figures.ipynb
```

Run all cells in the Notebook and final comparison tables will be written to `results/notebook/`, with final comparison tables in `results/notebook/final/`. Execution usually takes about 10–30 seconds afterdependencies are installed.

## Hardware and wiring

![Complete system wiring](../assets/wiring.png)

Follow the diagram with power disconnected. The INA226 logic supply is 3.3 V, its configured address is `0x44`, and the radar supply is 5 V. Power measurements cover the **radar-plus-relay branch**, not the whole system.

Keep the Wi-Fi source, ESP32, radar, and bed positions fixed. Estimate the bed ROI in millimeters relative to the radar, then set matching bounds in [`host/sensing_config.py`](../host/sensing_config.py) and [`firmware/include/SensingFeatureConfig.h`](../firmware/include/SensingFeatureConfig.h). The supplied model uses X = −1000 to 1000 mm and Y = 300 to 2100 mm; a new environment requires new data and model training.

## Configure and upload the device

Install PlatformIO and create the local Wi-Fi configuration from the example if it does not already exist:

```bash
python3 -m pip install platformio==6.2.0
cp firmware/include/WifiCredentials.example.h firmware/include/WifiCredentials.h
```

Enter your 2.4 GHz SSID and password in `WifiCredentials.h` and keep it local. The network must allow gateway ping responses for CSI traffic. Close other serial monitors, then build and upload:

```bash
python3 host/run_sensing.py build -e esp32dev
python3 host/run_sensing.py upload -e esp32dev
python3 -m serial.tools.list_ports
```

Replace `/dev/cu.usbserial-0001` below with your device's port. Firmware dependencies are specified in [`platformio.ini`](../firmware/platformio.ini).

## Collect data and train local models

Use one layout ID consistently. Collect separate training, validation, and test sessions:

```bash
python3 host/run_sensing.py collect --layout-id my_room_v1 --mode COLLECT --split train --rounds 10 --relay-installed --port /dev/cu.usbserial-0001
python3 host/run_sensing.py collect --layout-id my_room_v1 --mode COLLECT --split validation --rounds 10 --relay-installed --port /dev/cu.usbserial-0001
python3 host/run_sensing.py collect --layout-id my_room_v1 --mode COLLECT --split test --rounds 10 --relay-installed --port /dev/cu.usbserial-0001
```

Follow the prompts for EMPTY, SITTING, and LYING. Each state has 15 seconds to prepare and 30 seconds to hold the posture; a ten-round session takes about 22.5 minutes.

Install a C++11 compiler named `g++` for model-export verification. On macOS, use `xcode-select --install` if needed. Prepare the data, train, and upload the local models:

```bash
python3 host/run_sensing.py prepare --layout-id my_room_v1
python3 host/run_sensing.py train --layout-id my_room_v1 --evaluate-test
python3 host/run_sensing.py build -e esp32dev
python3 host/run_sensing.py upload -e esp32dev
```

Prepared features go to `host/features/my_room_v1/`, and model results go to `host/results/my_room_v1/`. Training installs model headers in `firmware/include/generated/`. Preparation and training reject existing output directories; use a new layout ID or preserve old outputs elsewhere before repeating.

## Compare Always On and Dynamic

After training and uploading local models, record the Always On baseline:

```bash
python3 host/run_sensing.py collect \
  --layout-id my_room_v1 --mode FUSION --split evaluation \
  --rounds 3 --prep 15 --record 30 \
  --relay-installed --ina226 --power-scope radar_relay_branch \
  --port /dev/cu.usbserial-0001
```

Repeat with `--mode DYNAMIC`, keeping the same person, placement, and schedule. Each run takes about 405 seconds and saves a session directory under `experiment_results/`.

In the Notebook, replace `SESSION_PATHS` with the two new directories and run the setup and measured-session analysis cells through **Power and radar timeline**. Later final-report cells still reproduce the bundled original experiment.

Compare accuracy, per-state recall, output coverage, mean branch power, and radar commanded ON time. Pending outputs count as errors. New-environment results are not expected to match the original room's numbers.

## Data and artifacts

| Location | Contents |
| --- | --- |
| [`results/final/evidence.zip`](../results/final/evidence.zip) | 39 selected inputs for the original analyses |
| [`results/final/`](../results/final/) | Published tables, summaries, figures, and input hashes |
| [`assets/evidence/`](../assets/evidence/) | Website figure exports and selected development tables |
| `experiment_results/` | New physical recordings, including session metadata, predictions, and sensor telemetry |

Full original raw CSI/IQ recordings are not bundled. The package supports saved-data analysis and model retraining from prepared features; reproducing the complete raw-to-feature collection requires hardware.

## Reproduction scope and verification

A fresh virtual-environment installation and complete Notebook execution succeeded without local recordings or saved model directories, producing 20 previews and seven tables matching the published results. Optional retraining from the bundled feature table also reproduced 56.6% CSI and 91.8% fusion test accuracy, with C++ and Python class predictions matching on 409 validation windows.

Physical recollection and USB flashing were not repeated in this verification. Use `python3 host/run_sensing.py --help` to inspect the supported workflow commands.
