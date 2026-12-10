# Uncertainty-Active-Sensing

- Project number: 07
- Team member: Vincent Chen
- Project website: [GitHub Pages](https://eggy99367.github.io/Uncertainty-Active-Sensing/)
- Demo: [Video demonstration](https://youtu.be/TXXRg74GzHQ)
- Midterm checkpoint presentation (November 10, 2026): [PDF](docs/midterm-checkpoint.pdf), [PPTX source](docs/midterm-checkpoint.pptx), [Google Slides](https://docs.google.com/presentation/d/1AIQOZ8h18QVi5dNpTS-bUumerZqz1pCkSszEg5xcl6A/edit?usp=sharing).
- Final presentation: not yet available.

## Problem and approach

This project investigates the recognition-versus-power tradeoff in bedside sensing. An ESP32 classifies **EMPTY**, **SITTING**, and **LYING** using Wi-Fi channel state information (CSI) and an intermittently powered LD2450 radar.

Feature extraction, random-forest inference, radar control, and LED updates run on the ESP32. The computer trains and exports models, starts captures, records telemetry, and analyzes results in Jupyter. The implemented controller retains recent radar-assisted confirmations and requests refreshes when they expire or CSI indicates change.

<p align="center">
  <img src="assets/device.jpeg" alt="Physical prototype with the ESP32, radar, relay, INA226, and five indicator LEDs" width="420">
</p>

Physical prototype. See the [wiring and installation guide](docs/reproduction.md#hardware-and-wiring) for connections.

## Main findings

The final physical comparison uses one session per policy with the same model and scheduled workload. Pending outputs count as errors. Dynamic refers to the final `radar_hold_v1` controller; earlier policy experiments remain documented in the analysis notebook.

| Policy | Accuracy | Mean radar + relay power | Radar commanded ON |
| --- | ---: | ---: | ---: |
| Always On | 86.3% | 0.962 W | 100.0% |
| Dynamic | 72.8% | 0.466 W | 48.3% |


- Dynamic reduced average **radar-plus-relay branch power by 51.5%**, with a **13.5 percentage-point accuracy decrease** relative to Always On.
- This excludes ESP32, LEDs, the Wi-Fi source, and the host; it is not a whole-system energy-saving result.
- The separate 403-window offline test achieved 56.6% CSI accuracy and 91.8% fusion accuracy. These are different sessions from the physical comparison above.
- Results, figures, and source hashes are available in [`results/final/`](results/final/).

## Implementation, tests, and limits

- Implemented: device-aligned two-second features, exported C++ models, Dynamic confirmation/change control, relay switching, INA226 measurement, five LEDs, capture tools, and Notebook analysis.
- Checked: firmware compilation, C++/Python model agreement on 409 validation windows, recorded power-cycle communication recovery, and Notebook reproduction from a clean staged source snapshot.
- Limits: one room and one experimenter, one physical session per policy, correlated windows, and no demonstrated five-second posture-change response.
- LYING remains unreliable: Dynamic recall was 50.0%. The INA226/multimeter discrepancy remains unresolved, so absolute power accuracy has not been independently calibrated.
- The device boots in COLLECT mode and currently needs host configuration to start DYNAMIC; computer assistance is not required for model inference itself.
- Reproduction scope and verification limits are documented in the [reproduction guide](docs/reproduction.md#reproduction-scope-and-verification).

## Quick start: inspect results without hardware

- Clone the repository and enter its root:

```bash
git clone https://github.com/Eggy99367/Uncertainty-Active-Sensing.git
cd Uncertainty-Active-Sensing
```

- Use the tested macOS/Python 3.13.9 environment and install the analysis dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r host/requirements-notebook.txt
```

- Open the Notebook, select that environment's kernel, and run all cells in order:

```bash
python3 -m jupyterlab notebooks/project_figures.ipynb
```

- The bundled [`evidence.zip`](results/final/evidence.zip) supplies 39 selected inputs; no hardware, credentials, paid service, GPU, or external dataset download is needed for analysis.
- Expected output: 17 figure previews and comparison tables under `results/notebook/`, normally in approximately 10-30 seconds after installation. Published files remain in `results/final/`.
- Run All does not retrain, access hardware, or upload firmware. Recorded-data simulations are labeled separately from physical measurements.
- Setup smoke test: `python3 host/run_sensing.py --help`.
- Follow [installation, wiring, device execution, training, and data instructions](docs/reproduction.md) for the complete workflow and its tested scope.

## Repository and entry points

| Location | Purpose and entry points |
| --- | --- |
| [`firmware/`](firmware/) | ESP32 implementation; [`src/main.cpp`](firmware/src/main.cpp) and [`platformio.ini`](firmware/platformio.ini) |
| [`firmware/include/generated/`](firmware/include/generated/) | Deployed CSI/fusion model headers and feature/model configuration |
| [`host/`](host/) | [`run_sensing.py`](host/run_sensing.py) for collect/prepare/train/build/upload; [`train_embedded_models.py`](host/train_embedded_models.py) for model export |
| [`notebooks/project_figures.ipynb`](notebooks/project_figures.ipynb) | All current analysis, figures, and evidence-archive checks |
| [`results/final/`](results/final/) | Selected inputs, hashes, measured tables, and PNG/PDF/SVG figures |
| [`docs/reproduction.md`](docs/reproduction.md) | Environment, hardware, exact commands, data formats, result-to-input mapping, and limitations |
| [`index.html`](index.html), [`assets/`](assets/) | Website source and supporting images |

Local full recordings, prepared working datasets, credentials, and generated Notebook output are ignored by Git. Earlier host utilities remain historical workflows; use the entry points above for the final system.

## Contribution and credits

- **Vincent Chen:** project integration, hardware setup, experimental data collection, evaluation, and demonstration. The project artifacts include firmware/host integration, the model-export workflow, Dynamic control, and the reproducible analysis package.
- External software includes Espressif/Arduino-ESP32, ESP32Ping, NumPy, pandas, scikit-learn, joblib, pyserial, Matplotlib, and Jupyter. External components retain their applicable licenses; sources are listed in [references and software credits](#references-and-software-credits).
- The midterm checkpoint PDF and exported PPTX source are stored in `docs/` and linked above and from the website. The final presentation PDF, source, and dated website links must be added before final submission.

## References and software credits

The implementation uses Espressif's CSI facilities, the Arduino-ESP32 environment, ESP32Ping, NumPy, pandas, scikit-learn, joblib, pyserial, Matplotlib, and Jupyter. External components retain their applicable licenses.

- [Espressif Wi-Fi CSI documentation](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-guides/wifi-driver/wifi-vendor-features.html#wi-fi-channel-state-information)
- [Arduino core for ESP32](https://github.com/espressif/arduino-esp32)
- [ESP32Ping by marian-craciunescu](https://github.com/marian-craciunescu/ESP32Ping)
- [PlatformIO Core installation](https://docs.platformio.org/en/latest/core/installation/methods/installer-script.html)
- [scikit-learn ensemble documentation](https://scikit-learn.org/stable/modules/ensemble.html#forest)
- [Texas Instruments INA226 datasheet](https://www.ti.com/lit/ds/symlink/ina226.pdf)