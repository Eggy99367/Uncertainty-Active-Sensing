import argparse
import json
import hashlib
import shutil
import subprocess
from pathlib import Path
import joblib
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.metrics import accuracy_score, balanced_accuracy_score, classification_report, confusion_matrix, f1_score
from select_posture_features import CSI, RADAR
from sensing_features import FEATURE_VERSION
from sensing_config import ROI

LABELS = ["EMPTY", "SITTING", "LYING"]

def scores(y, predicted):
    return {'accuracy': accuracy_score(y, predicted), 'balanced_accuracy': balanced_accuracy_score(y, predicted), 'macro_f1': f1_score(y, predicted, labels=LABELS, average='macro', zero_division=0)}

def plot_confusion(y, predicted, model, path):
    matrix = confusion_matrix(y, predicted, labels=LABELS)
    fig, ax = plt.subplots(figsize=(6, 5))
    image = ax.imshow(matrix, cmap='Blues')
    for i in range(3):
        for j in range(3):
            ax.text(j, i, str(matrix[i, j]), ha='center', va='center', color='white' if matrix[i, j] > matrix.max() / 2 else 'black')
    ax.set(xticks=range(3), xticklabels=LABELS, yticks=range(3), yticklabels=LABELS, xlabel='Predicted', ylabel='True', title=f'{model} | held-out evaluation')
    fig.colorbar(image, ax=ax)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)

def export_header(bundle, path, namespace):
    pipe = bundle['pipeline']
    imputer, forest = (pipe[0], pipe[1])
    indicators = imputer.indicator_.features_.tolist()
    class_count = len(forest.classes_)
    nodes, roots = ([], [])
    for estimator in forest.estimators_:
        tree = estimator.tree_
        offset = len(nodes)
        roots.append(offset)
        for index in range(tree.node_count):
            probs = tree.value[index][0]
            probs = probs / probs.sum()
            left = int(tree.children_left[index])
            right = int(tree.children_right[index])
            nodes.append((float(tree.threshold[index]), probs, int(tree.feature[index]), left + offset if left >= 0 else -1, right + offset if right >= 0 else -1))
    if len(nodes) >= 32767:
        raise ValueError('Node count exceeds int16_t capacity')
    lines = ['#pragma once', '#include <cmath>', '#include <cstdint>', f'namespace {namespace} {{', f"constexpr int kInputCount = {len(bundle['features'])};", f'constexpr int kClassCount = {class_count};', 'static const char* const kFeatureNames[] = {' + ','.join((json.dumps(f) for f in bundle['features'])) + '};', 'static const char* const kLabels[] = {' + ','.join((json.dumps(str(v)) for v in forest.classes_)) + '};', f'struct Node {{ double threshold; float probability[{class_count}]; int16_t feature, left, right; }};', 'static const Node kNodes[] = {']
    for threshold, probs, feature, left, right in nodes:
        probability = ','.join((f'{float(v):.9e}f' for v in probs))
        lines.append(f'{{{threshold:.17g},{{{probability}}},{feature},{left},{right}}},')
    lines += ['};', 'static const int16_t kRoots[] = {' + ','.join(map(str, roots)) + '};', 'inline void predict(const float* input, float* probability) {', f"float values[{len(bundle['features']) + len(indicators)}];"]
    for i, median in enumerate(imputer.statistics_):
        lines.append(f'values[{i}] = std::isnan(input[{i}]) ? static_cast<float>({median:.17g}) : input[{i}];')
    for offset, index in enumerate(indicators, len(bundle['features'])):
        lines.append(f'values[{offset}] = std::isnan(input[{index}]) ? 1.0f : 0.0f;')
    lines += [f'for (int c = 0; c < {class_count}; ++c) probability[c] = 0.0f;', 'for (int16_t root : kRoots) {', 'int16_t index = root;', 'while (kNodes[index].left >= 0) {', 'const Node& node = kNodes[index];', 'index = values[node.feature] <= node.threshold ? node.left : node.right;', '}', f'for (int c = 0; c < {class_count}; ++c) probability[c] += kNodes[index].probability[c];', '}', f'for (int c = 0; c < {class_count}; ++c) probability[c] /= {len(roots)}.0f;', '}', '}']
    path.write_text('\n'.join(lines) + '\n')
    return {'nodes': len(nodes), 'trees': len(roots), 'estimated_node_and_root_bytes': len(nodes) * ((8 + 4 * class_count + 6 + 7) // 8 * 8) + len(roots) * 2}

def verify_cpp(bundle, header, namespace, data, output):
    class_count = len(bundle['pipeline'][-1].classes_)
    harness = output / f'{namespace}_verify.cpp'
    binary = output / f'{namespace}_verify'
    harness.write_text(f'#include <iostream>\n#include <iomanip>\n#include <cstdlib>\n#include <string>\n#include "{header.name}"\nint main() {{\nfloat values[{namespace}::kInputCount], p[{class_count}]; std::string token;\nwhile (std::cin >> token) {{ values[0] = std::strtof(token.c_str(), nullptr);\nfor (int i=1; i<{namespace}::kInputCount; ++i) {{ std::cin >> token; values[i]=std::strtof(token.c_str(), nullptr); }}\n{namespace}::predict(values,p); std::cout << std::setprecision(9);\nfor (int c=0; c<{class_count}; ++c) std::cout << (c ? " " : "") << p[c]; std::cout << "\\n";\n}} }}\n')
    subprocess.run(['g++', '-std=c++11', '-O2', str(harness), '-o', str(binary)], check=True)
    values = data[bundle['features']].to_numpy(dtype=np.float32)
    text = '\n'.join((' '.join((str(v) for v in row)) for row in values)) + '\n'
    result = subprocess.run([str(binary)], input=text, text=True, capture_output=True, check=True)
    actual = np.array([list(map(float, line.split())) for line in result.stdout.splitlines()])
    expected = bundle['pipeline'].predict_proba(data[bundle['features']])
    error = float(np.max(np.abs(actual - expected)))
    if error > 2e-06 or not np.array_equal(actual.argmax(axis=1), expected.argmax(axis=1)):
        raise RuntimeError(f'C++ prediction mismatch: {namespace}, error={error}')
    binary.unlink()
    return {'verified_windows': len(data), 'max_probability_error': error, 'class_predictions_match': True, 'platform': 'Host C++11; excludes ESP32 memory and runtime measurements'}

def train(source, output, request_budget=0.2, evaluate_test=False):
    if output.exists():
        raise FileExistsError(f'Output already exists: {output}')
    df = pd.read_csv(source)
    if 'feature_version' not in df or 'complete_window' not in df or (not df['feature_version'].eq(FEATURE_VERSION).all()):
        raise ValueError('Rebuild raw recordings with prepare_sensing_dataset.py before training')
    if not df['quality_ok'].isin([True, False]).all() or (df['quality_ok'] & ~df['complete_window']).any():
        raise ValueError('Invalid window quality or incomplete training windows')
    if df.groupby('session')['split'].nunique().gt(1).any() and (not df['session'].str.contains('_rounds_').all()):
        raise ValueError('Sessions must not be shared between data splits')
    usable = df[df['quality_ok'] & df['split'].ne('gap')]
    parts = {key: usable[usable['split'] == key] for key in ('train', 'validation', 'test')}
    for split in ('train', 'validation') + (('test',) if evaluate_test else ()):
        if set(parts[split]['stage']) != {'EMPTY', 'SITTING', 'LYING'}:
            raise ValueError(f'Split {split} must contain all three states')
    output.mkdir(parents=True)
    bundles, sizes, verification, candidates, metrics = ({}, {}, {}, [], [])
    for name, features in {'csi': CSI, 'fusion': CSI + RADAR}.items():
        best = None
        for trees, depth in [(8, 3), (8, 4), (16, 4), (16, 5)]:
            model = make_pipeline(SimpleImputer(strategy='median', add_indicator=True, keep_empty_features=True), RandomForestClassifier(n_estimators=trees, max_depth=depth, class_weight='balanced', random_state=42, n_jobs=2))
            model.fit(parts['train'][features], parts['train']['stage'])
            validation = scores(parts['validation']['stage'], model.predict(parts['validation'][features]))
            nodes = sum((tree.tree_.node_count for tree in model[-1].estimators_))
            candidates.append({'model': name, 'trees': trees, 'depth': depth, 'nodes': nodes, **validation})
            rank = (validation['macro_f1'], -nodes)
            if best is None or rank > best[0]:
                best = (rank, model)
        bundle = {'pipeline': best[1], 'features': features, 'window_seconds': 2, 'feature_version': FEATURE_VERSION, 'roi_mm': list(ROI), 'labels': best[1][-1].classes_.tolist(), 'fit_split': 'train only', 'max_depth': best[1][-1].max_depth}
        bundles[name] = bundle
        joblib.dump(bundle, output / f'{name}.joblib')
        header = output / f'{name}_model.h'
        sizes[name] = export_header(bundle, header, 'Embedded' + name.title())
        verification[name] = verify_cpp(bundle, header, 'Embedded' + name.title(), parts['validation'], output)
        evaluation = 'test' if evaluate_test else 'validation'
        evaluated = best[1].predict(parts[evaluation][features])
        metrics.append({'model': name, 'evaluation_split': evaluation, **scores(parts[evaluation]['stage'], evaluated)})
        report = classification_report(parts[evaluation]['stage'], evaluated, labels=['EMPTY', 'SITTING', 'LYING'], output_dict=True, zero_division=0)
        pd.DataFrame(report).T.to_csv(output / f'{name}_{evaluation}_report.csv')
        plot_confusion(parts[evaluation]['stage'], evaluated, name.upper(), output / f'{name}_{evaluation}_confusion_matrix.png')
        record = parts[evaluation][['session', 'stage', 'window', 'round']].copy()
        record['predicted_stage'] = evaluated
        record.to_csv(output / f'{name}_{evaluation}_predictions.csv', index=False)
        print(f'{name}: {sizes[name]}, {verification[name]}', flush=True)
    pd.DataFrame(candidates).to_csv(output / 'model_candidates_validation.csv', index=False)
    pd.DataFrame(metrics).to_csv(output / 'standalone_metrics.csv', index=False)
    predictions = {}
    for split in ('validation', 'test') if evaluate_test else ('validation',):
        part = parts[split]
        csi = bundles['csi']['pipeline']
        fusion = bundles['fusion']['pipeline']
        predictions[split] = (csi.predict_proba(part[CSI]).max(axis=1), csi.predict(part[CSI]), fusion.predict(part[CSI + RADAR]))
    curve = []
    confidence, csi_pred, fusion_pred = predictions['validation']
    for threshold in np.linspace(0, 1, 201):
        requested = confidence < threshold
        predicted = np.where(requested, fusion_pred, csi_pred)
        curve.append({'threshold': threshold, 'requested_window_fraction': float(requested.mean()), **scores(parts['validation']['stage'], predicted)})
    policies = []
    evaluation = 'test' if evaluate_test else 'validation'
    confidence, csi_pred, fusion_pred = predictions[evaluation]
    selected_policy = None
    for budget in sorted(set((0, 0.1, 0.2, 0.3, 0.5, 1.0, request_budget))):
        feasible = [row for row in curve if row['requested_window_fraction'] <= budget]
        selected = max(feasible, key=lambda row: (row['macro_f1'], -row['requested_window_fraction']))
        if budget == request_budget:
            selected_policy = selected
        requested = confidence < selected['threshold']
        predicted = np.where(requested, fusion_pred, csi_pred)
        policies.append({'validation_request_budget': budget, 'threshold': selected['threshold'], 'validation_request_fraction': selected['requested_window_fraction'], 'validation_macro_f1': selected['macro_f1'], 'evaluation_split': evaluation, 'evaluation_request_fraction': float(requested.mean()), **{f'evaluation_{k}': v for k, v in scores(parts[evaluation]['stage'], predicted).items()}})
    pd.DataFrame(curve).to_csv(output / 'threshold_curve_validation.csv', index=False)
    pd.DataFrame(policies).to_csv(output / 'dynamic_policy_evaluation.csv', index=False)
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.plot([r['requested_window_fraction'] for r in curve], [r['macro_f1'] for r in curve], label='Validation threshold sweep')
    ax.scatter([r['evaluation_request_fraction'] for r in policies], [r['evaluation_macro_f1'] for r in policies], label=f'{evaluation.title()}: selected policies')
    ax.set(xlabel='Fraction of windows requesting radar (offline)', ylabel='Macro-F1', xlim=(0, 1), ylim=(0, 1.05), title='Radar requests versus classification performance')
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(output / 'dynamic_tradeoff.png', dpi=160)
    plt.close(fig)
    model_id = hashlib.sha256((output / 'csi_model.h').read_bytes() + (output / 'fusion_model.h').read_bytes()).hexdigest()[:16]
    (output / 'model_config.h').write_text(f'''#pragma once\n#include <cstdint>\nnamespace EmbeddedConfig {{\nconstexpr const char* FeatureVersion = "{FEATURE_VERSION}";\nconstexpr const char* ModelId = "{model_id}";\nconstexpr int Roi[] = {{{','.join((str(v) for v in ROI))}}};\nconstexpr uint32_t WindowMs = 2000;\nconstexpr float Threshold = {selected_policy['threshold']:.9e}f;\n''' + '}\n')
    provenance_path = source.with_name('dataset.json')
    provenance = json.loads(provenance_path.read_text()) if provenance_path.exists() else {}
    configuration = {'source_windows': str(source.resolve()), 'feature_version': FEATURE_VERSION, 'roi_mm': list(ROI), 'dataset_provenance': provenance, 'model_id': model_id, 'request_budget': request_budget, 'selected_policy': selected_policy, 'test_evaluated': evaluate_test, 'feature_window_seconds': 2, 'split_sessions': {split: sorted(parts[split]['session'].unique().tolist()) for split in parts}, 'target_response_seconds': 5, 'models': sizes, 'cpp_verification': verification, 'model_and_policy_selection': 'Validation only; models remain fitted on train only', 'confidence': 'Uncalibrated maximum forest probability', 'limitations': ['Requests are per-window offline simulations, not measured radar duty cycle', 'Simulations assume radar features are immediately available', 'No measured startup time, power consumption, or energy savings', 'Five-second response has not been demonstrated', 'Evaluation validity depends on the supplied session or round splits', 'Host C++ parity is not an ESP32 RAM, flash, or latency measurement']}
    (output / 'embedded_config.json').write_text(json.dumps(configuration, indent=2) + '\n')
    print(pd.DataFrame(policies).to_string(index=False), flush=True)
    print(f'Saved: {output.resolve()}', flush=True)

def install_models(source, firmware):
    config = json.loads((source / 'embedded_config.json').read_text())
    if config.get('feature_version') != FEATURE_VERSION:
        raise ValueError('Model feature version does not match firmware')
    for name, expected in (('csi', CSI), ('fusion', CSI + RADAR)):
        bundle = joblib.load(source / f'{name}.joblib')
        if bundle['features'] != expected or bundle.get('feature_version') != FEATURE_VERSION or bundle.get('roi_mm') != list(ROI):
            raise ValueError(f'Invalid model schema: {name}')
    destination = firmware / 'include' / 'generated'
    destination.mkdir(parents=True, exist_ok=True)
    for name in ('csi_model.h', 'fusion_model.h', 'model_config.h'):
        shutil.copyfile(source / name, destination / name)
    (destination / 'deployment.json').write_text(json.dumps(config, indent=2) + '\n')
    print(f'Installed headers: {destination.resolve()}', flush=True)

def main():
    parser = argparse.ArgumentParser(description='Train compact forests, export C++ models, and simulate radar requests')
    parser.add_argument('--windows', type=Path, default=Path('host/features/room_roi300_v1/windows_2s.csv'))
    parser.add_argument('--output', type=Path, default=Path('host/results/room_roi300_v1'))
    parser.add_argument('--request-budget', type=float, default=0.2)
    parser.add_argument('--evaluate-test', action='store_true', help='Evaluate the reserved test split after model and policy selection')
    parser.add_argument('--install-firmware', type=Path)
    parser.add_argument('--install-only', action='store_true')
    args = parser.parse_args()
    if not 0 <= args.request_budget <= 1:
        parser.error('Request budget must be between 0 and 1')
    if not args.install_only:
        train(args.windows, args.output, args.request_budget, args.evaluate_test)
    if args.install_firmware:
        install_models(args.output, args.install_firmware)
    elif args.install_only:
        parser.error('--install-only requires --install-firmware')


if __name__ == "__main__":
    main()
