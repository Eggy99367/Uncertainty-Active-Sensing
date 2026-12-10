# Final experimental results

The implemented ESP32 system demonstrates a measured tradeoff between recognition and radar-branch power. In one controlled session per policy, the revised dynamic controller reduced radar-plus-relay average power by 51.5% relative to always-on fusion, while accuracy decreased from 86.3% to 72.8%. These are preliminary physical measurements from one room and one experimenter, not a demonstration of reliable five-second posture recognition or total-system energy savings.

## Physical comparison

| Policy | Correct / labeled windows | Accuracy | Macro-F1 | Final-output coverage | Mean branch power | Branch energy | Radar commanded ON |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Always On | 107 / 124 | 86.3% | 0.856 | 100.0% | 0.962 W | 379.86 J | 100.0% |
| Dynamic original | 33 / 124 | 26.6% | 0.219 | 82.3% | 0.206 W | 81.37 J | 21.0% |
| Dynamic revised | 91 / 125 | 72.8% | 0.771 | 85.6% | 0.466 W | 184.05 J | 48.3% |

![Measured tradeoff](measured_tradeoff.png)

The revised policy improves accuracy by 46.2 percentage points over the original dynamic policy while drawing more branch power. Relative to Always On, it loses 13.5 percentage points of accuracy and reduces mean branch power by 51.5%. The original dynamic policy reduces mean branch power by 78.6%, but its recognition performance is poor. The measurements establish a tradeoff, rather than preserving always-on accuracy at lower power.

These figures use final outputs only as successful recognition. Pending or invalid outputs remain in the accuracy denominator and count as errors. For the revised policy, 18 of 125 labeled windows are pending. Among its 107 final outputs, 91 are correct (85.0%); this conditional accuracy must not replace the primary 72.8% result.

The energy values integrate approximately 395 seconds of each session. They include the scheduled transition periods as well as the recorded posture periods. Accuracy uses only complete two-second windows inside labeled posture periods. The energy and accuracy denominators therefore intentionally differ.

![Measured power over time](branch_power_trace.png)

The time traces use one-second means for readability. Energy and mean-power tables use the original valid samples rather than this visual aggregation.

## Per-state results and failures

Values below are recall, with pending outputs counted as errors.

| Scheduled state | Always On | Dynamic original | Dynamic revised |
| --- | ---: | ---: | ---: |
| EMPTY | 42/42 (100.0%) | 5/42 (11.9%) | 40/42 (95.2%) |
| SITTING | 41/42 (97.6%) | 27/42 (64.3%) | 31/43 (72.1%) |
| LYING | 24/40 (60.0%) | 1/40 (2.5%) | 20/40 (50.0%) |

![Per-state recall](per_state_recognition.png)

![Confusion counts](measured_confusion.png)

LYING remains the weakest class even with always-on fusion. In the revised dynamic run, the three LYING phases yield 11/14, 8/14, and 1/12 correct windows. The last phase includes seven SITTING outputs, one EMPTY output, and three pending outputs. This within-session variability limits claims about stability.

Inspection of the recorded features also found fresh fusion windows with no in-ROI radar target and an EMPTY prediction during a scheduled LYING period. Other fresh windows predicted SITTING while a target was present. These observations support investigating tracking after a power cycle and posture-feature ambiguity. They do not establish a single hardware or physical cause. Holding a recent result alone does not eliminate errors in fresh radar-assisted predictions.

## Evaluation setup and definitions

- Hardware: classic ESP32, Wi-Fi CSI source, LD2450 radar, a mechanical relay controlled through a 2N2222A, and an INA226 module with a nominal 0.1-ohm R100 shunt.
- Model ID: `6bfce21ff4bbbebe`; feature version: `csi4b_device2s_roi300_v2`.
- Features: eight CSI features and nine radar features; 17 features for fusion.
- ROI: X from -1000 to 1000 mm, Y from 300 to 2100 mm.
- Each comparison session: three rounds of EMPTY, SITTING, LYING; 15 seconds for each transition followed by 30 seconds for each recorded state; total approximately 405 seconds.
- Analysis trims the first and last five seconds of each session. It does not trim five seconds from each individual posture phase. Predictions must have their entire two-second window inside a labeled phase.
- Scheduled states are experimental labels. Actual posture changes were not independently instrumented. Different alignment of windows with phase boundaries produces 124 versus 125 labeled windows.
- The original dynamic run's reported early movement in the last two seconds is already outside the analyzed interval because of the final five-second trim.
- Macro-F1 averages the EMPTY, SITTING, and LYING F1 scores. Unknown/pending outputs contribute false negatives for their scheduled class.
- Final-output coverage is the fraction of labeled windows with source CSI, FUSION, or FUSION_HELD. CSI_PENDING and RADAR_PENDING are not final outputs.
- Radar ON fraction uses firmware-commanded state integrated over valid power intervals; it is not a measurement of RF emission or successful human tracking.
- Power uses trapezoidal integration of valid, unclipped adjacent INA226 samples, excluding gaps over 0.2 seconds. Recorded sampling is approximately 50 Hz. Coverage is above 99.99% in all three sessions, with zero invalid or clipped samples in the analyzed power records.
- The comparison contains one session per policy, collected sequentially with the same scheduled workload, room arrangement, model, and logging settings. The three rounds and adjacent windows are not independent repeated session trials. No confidence interval or statistical significance claim is made.

## Measurement boundary

The shunt is upstream of both the relay module's VCC and COM. Power therefore includes the relay module and radar branch, including their sampled startup and switching behavior. It excludes ESP32, the GPIO LEDs, the INA226 logic supply, the Wi-Fi source, and the host computer.

The relay remains energized during the always-on baseline. This comparison does not establish savings against a separately wired always-on system without a relay. A mechanical relay can consume power throughout its energized period; that load is already included and must not be added again.

The mismatch between multimeter supply voltage and INA226 voltage has not been resolved, and absolute current/power accuracy has not been independently calibrated. High sample validity is not proof of metrological accuracy. Short switching transients may be smoothed or missed by the sampling and conversion settings. Treat absolute watt and joule values, and the derived reduction, as provisional measurements under this setup.

## Offline classification is a separate result

| Model | Held-out test windows | Accuracy | Macro-F1 |
| --- | ---: | ---: | ---: |
| CSI only | 403 | 56.6% | 0.568 |
| CSI + radar fusion | 403 | 91.8% | 0.920 |

Training, validation, and test use separate capture sessions, with 407, 409, and 403 usable labeled windows respectively. Model selection uses validation; models remain fitted on training only. Both exported forests contain 16 trees. CSI has 442 nodes and fusion has 392; estimated node/root storage is 14,176 and 12,576 bytes respectively, not total firmware memory.

Host C++ export verification matches Python class predictions on 409 validation windows, with maximum probability errors below 1.3e-7. This checks export parity and does not measure physical-device classification quality or end-to-end latency.

The 91.8% offline fusion accuracy and 86.3% physical always-on accuracy are from different evaluation sessions and protocols. Do not merge them or select one as though they measured the same trial. Offline per-window request budgets and recorded-data policy replay are development evidence and are not included as physical energy results.

## Communication recovery

| Hardware check | Cycles | Mean first frame | First-frame range | Mean third frame |
| --- | ---: | ---: | ---: | ---: |
| Communication-only check | 5 | 913.2 ms | 912-915 ms | 1090.8 ms |
| INA226 + relay check | 5 | 932.0 ms | 912-1004 ms | 1108.8 ms |

![Communication recovery](communication_recovery.png)

Each cycle uses 10 seconds commanded OFF and 20 seconds commanded ON. Latency starts at the firmware RADAR_POWER event, not an oscilloscope measurement of relay contact closure. A complete frame can contain zero detected targets; these measurements establish communication recovery, not reliable human-tracking or posture-recognition readiness.

The second check has an unweighted mean of cycle means of 0.01609 W OFF and 0.96223 W ON. These checks are not additional repeated full recognition sessions.

## Revised controller and demonstration

The revised `radar_hold_v1` controller retains a radar-fusion confirmation until it expires or CSI changes invalidate it. It requests a refresh eight seconds after confirmation, with a 12-second confirmation lifetime. Two consecutive fusion windows must agree before a confirmation is cached. Minimum OFF time is three seconds, minimum ON time is three seconds, maximum ON time is ten seconds, and the periodic audit interval is 30 seconds. This version uses CSI change detection, confirmation availability, refresh, and audit logic; it is not solely a maximum-confidence threshold policy.

The current demo adds three state LEDs, a blue dynamic radar-enable LED, and a white output-update pulse. Later display-only changes permit provisional highest-probability CSI display while final recognition is pending. They do not retroactively turn pending outputs in the reported sessions into correct results. White pulses can accompany held, pending, or invalid outputs and are not proof of a fresh successful inference. The video demonstrates one execution and does not replace quantitative evaluation.

Three later 180-second dynamic captures are demonstration logs without manual posture annotations. They are excluded from accuracy and response-time claims. These files are not required to reproduce the results in this package.

The five-second posture-change response target remains unverified. Firmware inference execution (p95 approximately 1.21 ms in the revised run) excludes feature accumulation, radar warmup, confirmation, and sensor tracking. It is not end-to-end response time. Request-age flags similarly are not counts of independently measured posture changes.

## Reproduce these tables and figures

All plotting implementations now live in [`notebooks/project_figures.ipynb`](../../notebooks/project_figures.ipynb), which also includes historical plots and inline previews. The `host/` commands below remain supported forwarding entry points and require that notebook to be present. Add future plotting code to the same notebook.

From the repository root, using Python 3.13 (the tested runtime):

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r host/requirements.txt
python3 -B host/summarize_final_results.py
```

The analysis uses `evidence.zip` in this folder and needs no connected hardware, credentials, firmware upload, or ignored experiment directories. It writes the CSV, JSON, PNG, PDF, and SVG files alongside this document, overwriting generated outputs. Expect approximately 10-30 seconds on a typical laptop after dependencies are installed. Each figure is date-free.

To write results elsewhere while using the same archive:

```bash
python3 -B host/summarize_final_results.py --output /tmp/uas-final-check
```

Only when intentionally refreshing the archived evidence from the original local recordings:

```bash
python3 -B host/summarize_final_results.py --refresh-evidence
```

`evidence_manifest.json` lists each archived source path, byte size, and SHA-256, plus the archive hash. It preserves capture metadata and timestamps for traceability. `evidence.zip` contains the recorded CSV/JSON inputs for the three sessions and the two hardware checks, exported offline test predictions and model metadata, and the prepared feature-window table. It omits large raw CSI/IQ recordings and model-training bundles. This package reproduces the reported analysis; it does not by itself reconstruct the feature table from raw CSI or reproduce physical acquisition. The source paths identify the original sessions.

Main outputs:

- `measured_comparison.csv`: session-level accuracy, coverage, power, energy, and duty cycle.
- `per_state_results.csv` and `per_round_results.csv`: class and round breakdowns.
- `evaluated_predictions.csv`: the actual evaluated windows and pending-as-UNKNOWN labels.
- `revised_lying_diagnostics.csv`: revised-policy LYING predictions joined to the corresponding recorded ROI and target-position features.
- `offline_test_results.csv`: scores recomputed from saved test predictions.
- `hardware_cycles.csv`: individual communication-recovery cycles and available cycle power values.
- `summary.json`: machine-readable consolidated results.
- `measured_tradeoff`, `branch_power_trace`, `per_state_recognition`, `measured_confusion`, and `communication_recovery`: publication/export figures, each supplied as PNG, PDF, and SVG.

The evidence files contain local paths and capture times. No service credentials are needed to analyze them. Review sharing permissions and personal metadata before publishing the repository.

## Supported conclusion and next evidence needed

An ESP32 can execute the exported CSI/fusion models and control intermittent radar acquisition while recording measured branch power. Revising how confirmations are retained substantially improves the original dynamic controller, but the current measured reduction in branch power comes with lower recognition coverage and accuracy than always-on fusion. LYING recognition, power-cycle tracking, and unverified transition latency remain important limitations.

The next useful experiments are repeated paired policy sessions, fixed-posture radar restart tests, manually timestamped posture transitions, and a calibrated measurement at the full-system supply boundary. Until these are completed, do not claim unchanged recognition quality, five-second response, cross-room reliability, or total-system battery-life improvement.
