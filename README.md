# Uncertainty-Active-Sensing

- Project number: 07
- Team member: Vincent Chen
- Project website: [GitHub Pages](https://eggy99367.github.io/Uncertainty-Active-Sensing/)
- Demo: [Video demonstration](https://youtu.be/TXXRg74GzHQ)
- Midterm checkpoint presentation (November 10, 2026): [PDF](docs/midterm-checkpoint.pdf), [PPTX source](docs/midterm-checkpoint.pptx), [Google Slides](https://docs.google.com/presentation/d/1AIQOZ8h18QVi5dNpTS-bUumerZqz1pCkSszEg5xcl6A/edit?usp=sharing).
- Final presentation (December 10, 2026): [Slides PDF](docs/final-presentation.pdf).

## Project overview

Imagine going to bed each night without having to turn off the lights and find your way back in the dark. Simply lie down, and the lights gently dim on their own. Or imagine waking up in the middle of the night and sitting up to use the bathroom. A soft nightlight automatically turns on, helping you see without reaching for a switch.

To support this interaction, a system needs to detect more than a person’s presence. It must also determine the state of the person on the bed. Recognizing these states allows smart home devices to respond at the right time, reducing the need for manual operations.

However, cameras raise privacy concerns, especially in bedrooms, while additional wearable devices require users to remember to wear them consistently. Keeping an additional sensor running continuously also consumes energy. These challenges motivate me to explore an approach that balances recognition accuracy and energy consumption without requiring a camera or a wearable device.

This project continuously collects Wi-Fi channel state information (CSI) to observe bedside activity and selectively activates a radar when additional measurements are needed. The system recognizes three states: **EMPTY**, **SITTING**, and **LYING**. Its central research question is: How much can selective radar activation reduce radar power consumption, and how does that reduction affect recognition accuracy?

<p align="center">
  <img src="assets/device.jpeg" alt="Physical prototype with the ESP32, radar, relay, INA226, and five indicator LEDs" width="420">
</p>


## Technical approach and development process

The prototype combines an ESP32, an HLK-LD2450 radar, a relay controlled through a 2N2222A, an INA226 power monitor, and five indicator LEDs. The ESP32 performs feature extraction, model inference, radar control, and LED updates. The host computer handles training, model export, mode configuration, recording, and analysis.

The final recognition pipeline uses two-second windows with eight CSI features and nine radar features. Radar targets are filtered by a bed region of interest (ROI). Both deployed Random Forest models use **16 trees with a maximum depth of 4**, selected by validation Macro-F1 and exported as C++.

| Development stage | Approach and finding |
| --- | --- |
| Early sensing comparison | Compare CSI-only, radar-only, and fusion on 450 windows using five-fold GroupKFold by experimental round. Accuracy was 52.0%, 74.0%, and 78.4%, respectively, supporting feature fusion. |
| Embedded model selection | Use separate training, validation, and test sessions. Among the evaluated candidates, 16 trees and depth 4 achieved the highest validation Macro-F1 for both models. |
| Offline confidence thresholds | Use CSI alone when its highest class probability reaches a chosen threshold; otherwise select the recorded fusion result. A threshold of 0.485 means 48.5%. Higher thresholds use radar fusion more often. |
| Original physical switching | Request radar assistance, wait for usable measurements, then switch off. Without a confirmation cache, radar-OFF recognition relies on CSI or remains pending. |
| Revised Dynamic control | Retain fusion confirmations, detect CSI changes, and refresh information over time. Use recorded-data replay to support development, followed by physical evaluation. |

The final controller caches a confirmation after two consecutive fusion windows agree. It requests a refresh after eight seconds, expires the confirmation after twelve seconds, and can invalidate it earlier after repeated CSI changes. Minimum OFF and ON times are three seconds each, maximum ON time is ten seconds, and the periodic audit interval is thirty seconds.

If neither a valid confirmation nor a fresh fusion result is available, the system outputs `RADAR_PENDING`, for example while the restarted radar is accumulating measurements. Offline fusion-use fractions describe selection of recorded data, not physical radar ON time or energy savings.

## Evaluation and main results

Evaluation progressed from early sensing comparisons and model selection to offline threshold exploration, radar communication recovery, controller replay, and physical policy comparisons. The final physical comparison uses one session per policy with the same room, participant, model, and scheduled workload. Each session contains three rounds of EMPTY, SITTING, and LYING.

### Physical power–recognition tradeoff

| Policy | Accuracy | Final-output coverage | Mean radar + relay power | Radar commanded ON |
| --- | ---: | ---: | ---: | ---: |
| Always On | 86.3% | 100.0% | 0.962 W | 100.0% |
| Original Dynamic | 26.6% | 82.3% | 0.206 W | 21.0% |
| Revised Dynamic | 72.8% | 85.6% | 0.466 W | 48.3% |

Revised Dynamic reduced measured average **radar-plus-relay branch power by 51.5%**, with a **13.5 percentage-point accuracy decrease** relative to Always On. Compared with original Dynamic, it improved accuracy by 46.2 percentage points while increasing mean branch power. This comparison evaluates complete controllers and does not isolate the effect of each revision.

### Communication recovery and replay

The instrumented INA226-and-relay check recorded a mean first complete UART frame time of **932.0 ms**, with a range of 912–1004 ms over five power cycles.

Counterfactual replay achieved 78.2% accuracy with a 48.0% simulated radar commanded ON fraction, while the revised physical run achieved 72.8% with a 48.3% measured command-state fraction. These use different recordings and conditions.

### Remaining recognition errors

Revised Dynamic improved recall across all three states compared with the original controller. **LYING recall remained 50.0%**, versus 60.0% for Always On. LYING was often mistaken for SITTING, while pending outputs reduced recognition coverage.

## Assumptions, limitations, and next steps

- The system assumes a fixed Wi-Fi source, prototype, bed, and room layout, with at most one person in the sensing area.
- Experiments involved one room and one participant, with one physical session per policy. Consecutive windows are correlated and are not fully independent trials.
- Models are environment-specific. Reproducing the physical experiment in a new environment requires new training data and model retraining.
- Power measurements cover only the radar-plus-relay branch. Whole-system energy savings have not been established.
- The system has not yet maintained Always On recognition performance at lower power. LYING recognition and pending outputs remain important weaknesses.

Future work will improve LYING recognition and the radar control strategy, measure whole-system power consumption, and evaluate reliability through repeated experiments with different users and environments.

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
python3 -m ipykernel install --sys-prefix --name uas --display-name "UAS (.venv)"
```

- Open the Notebook, select **UAS (.venv)** as the kernel, and run all cells in order:

```bash
python3 -m jupyterlab notebooks/project_figures.ipynb
```

- The bundled [`evidence.zip`](results/final/evidence.zip) supplies 39 selected inputs; no hardware, credentials, paid service, GPU, or external dataset download is needed for analysis.
- Expected output from the current Notebook: 20 figure previews, including supplementary plots not shown on the website, and comparison tables under `results/notebook/`. Final comparison tables are written to `results/notebook/final/`, normally in approximately 10-30 seconds after installation. Published files remain in `results/final/`.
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
| [`assets/evidence/`](assets/evidence/) | Website figure exports and selected development tables |
| [`docs/reproduction.md`](docs/reproduction.md) | Environment, hardware, exact commands, data formats, result-to-input mapping, and limitations |
| [`index.html`](index.html), [`assets/`](assets/) | Website source and supporting images |

Local full recordings, prepared working datasets, credentials, and generated Notebook output are ignored by Git. Earlier host utilities remain historical workflows; use the entry points above for the final system.

## My contribution

**Vincent Chen:** hardware integration, sensor placement, data collection, feature processing, model training and C++ export, ESP32 deployment, selective radar control, physical evaluation, and analysis of tradeoffs and failure cases.

## References and software credits

1. Espressif Systems. [ESP-CSI: Wi-Fi CSI Sensing Applications](https://github.com/espressif/esp-csi). GitHub repository. Tools and examples for CSI acquisition and human-presence sensing.
2. eric-rolph. [esp32-radar-tracker](https://github.com/eric-rolph/esp32-radar-tracker). GitHub repository. Starting reference for HLK-LD2450 communication and target-data decoding.

The implementation also uses Arduino-ESP32, ESP32Ping, PlatformIO, NumPy, pandas, scikit-learn, joblib, pyserial, Matplotlib, and Jupyter. External components retain their applicable licenses. See the [reproduction guide](docs/reproduction.md) for the environment and toolchain.
