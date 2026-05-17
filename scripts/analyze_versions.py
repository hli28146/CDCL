#!/usr/bin/env python3
import csv
import os
import json

RESULTS_DIR = "data/results"

def load_csv(path):
    data = {}
    with open(path) as f:
        for r in csv.DictReader(f):
            data[r['filename']] = r
    return data

def analyze_version(name, solver_data, minisat_data):
    total = len(solver_data)
    sat = unsat = timeout = error = 0
    match = mismatch = 0
    cdcl_times = []
    ms_times = []
    cdcl_faster = ms_faster = 0

    for fn, sr in solver_data.items():
        result = sr.get('result', 'ERROR')
        if result == 'SATISFIABLE': sat += 1
        elif result == 'UNSATISFIABLE': unsat += 1
        elif result == 'TIMEOUT': timeout += 1
        else: error += 1

        mr = minisat_data.get(fn, {}).get('result', 'ERROR')
        if result not in ('TIMEOUT', 'ERROR', 'UNKNOWN') and mr not in ('TIMEOUT', 'ERROR', 'UNKNOWN'):
            if result == mr:
                match += 1
                try:
                    ct = float(sr['time'])
                    mt = float(minisat_data[fn]['time'])
                    cdcl_times.append(ct)
                    ms_times.append(mt)
                    if ct < mt: cdcl_faster += 1
                    elif mt < ct: ms_faster += 1
                except: pass
            else:
                mismatch += 1

    cdcl_times.sort()
    ms_times.sort()
    mean_ct = sum(cdcl_times) / len(cdcl_times) if cdcl_times else 0
    median_ct = cdcl_times[len(cdcl_times) // 2] if cdcl_times else 0
    mean_mt = sum(ms_times) / len(ms_times) if ms_times else 0
    median_mt = ms_times[len(ms_times) // 2] if ms_times else 0

    return {
        'name': name,
        'total': total,
        'sat': sat,
        'unsat': unsat,
        'timeout': timeout,
        'error': error,
        'solved': sat + unsat,
        'match': match,
        'mismatch': mismatch,
        'accuracy': f"{match/(match+mismatch)*100:.1f}" if (match+mismatch) > 0 else "0",
        'cdcl_mean': round(mean_ct, 3),
        'cdcl_median': round(median_ct, 3),
        'ms_mean': round(mean_mt, 3),
        'ms_median': round(median_mt, 3),
        'cdcl_faster': cdcl_faster,
        'ms_faster': ms_faster,
    }

def compare_versions(v1_data, v2_data, v3_data, minisat_data):
    improvements_v2 = {'newly_solved': 0, 'newly_timeout': 0, 'time_improved': 0, 'time_regressed': 0}
    improvements_v3 = {'newly_solved': 0, 'newly_timeout': 0, 'time_improved': 0, 'time_regressed': 0}

    for fn in v1_data:
        v1r = v1_data[fn].get('result', 'ERROR')
        v2r = v2_data.get(fn, {}).get('result', 'ERROR')
        v3r = v3_data.get(fn, {}).get('result', 'ERROR')

        v1_solved = v1r not in ('TIMEOUT', 'ERROR', 'UNKNOWN')
        v2_solved = v2r not in ('TIMEOUT', 'ERROR', 'UNKNOWN')
        v3_solved = v3r not in ('TIMEOUT', 'ERROR', 'UNKNOWN')

        if v2_solved and not v1_solved: improvements_v2['newly_solved'] += 1
        if not v2_solved and v1_solved: improvements_v2['newly_timeout'] += 1
        if v3_solved and not v1_solved: improvements_v3['newly_solved'] += 1
        if not v3_solved and v1_solved: improvements_v3['newly_timeout'] += 1

        if v1_solved and v2_solved:
            try:
                t1 = float(v1_data[fn]['time'])
                t2 = float(v2_data[fn]['time'])
                if t2 < t1 * 0.95: improvements_v2['time_improved'] += 1
                elif t2 > t1 * 1.05: improvements_v2['time_regressed'] += 1
            except: pass

        if v1_solved and v3_solved:
            try:
                t1 = float(v1_data[fn]['time'])
                t3 = float(v3_data[fn]['time'])
                if t3 < t1 * 0.95: improvements_v3['time_improved'] += 1
                elif t3 > t1 * 1.05: improvements_v3['time_regressed'] += 1
            except: pass

    return improvements_v2, improvements_v3

if __name__ == "__main__":
    v1 = load_csv(os.path.join(RESULTS_DIR, "v1_solver_out.csv"))
    v2 = load_csv(os.path.join(RESULTS_DIR, "v2_solver_out.csv"))
    v3 = load_csv(os.path.join(RESULTS_DIR, "v3_solver_out.csv"))
    ms = load_csv(os.path.join(RESULTS_DIR, "minisat_out.csv"))

    stats_v1 = analyze_version("v1", v1, ms)
    stats_v2 = analyze_version("v2", v2, ms)
    stats_v3 = analyze_version("v3", v3, ms)

    print("=" * 80)
    print("VERSION COMPARISON SUMMARY")
    print("=" * 80)

    for s in [stats_v1, stats_v2, stats_v3]:
        print(f"\n--- {s['name']} ---")
        print(f"  Solved: {s['solved']}/{s['total']} (SAT={s['sat']}, UNSAT={s['unsat']}, TIMEOUT={s['timeout']})")
        print(f"  Match: {s['match']}, Mismatch: {s['mismatch']}, Accuracy: {s['accuracy']}%")
        print(f"  CDCL Mean: {s['cdcl_mean']}s, Median: {s['cdcl_median']}s")
        print(f"  MiniSat Mean: {s['ms_mean']}s, Median: {s['ms_median']}s")
        print(f"  CDCL faster: {s['cdcl_faster']}, MiniSat faster: {s['ms_faster']}")

    imp_v2, imp_v3 = compare_versions(v1, v2, v3, ms)
    print(f"\n--- v1->v2 Improvements ---")
    print(f"  Newly solved: {imp_v2['newly_solved']}, Newly timeout: {imp_v2['newly_timeout']}")
    print(f"  Time improved: {imp_v2['time_improved']}, Time regressed: {imp_v2['time_regressed']}")

    print(f"\n--- v1->v3 Improvements ---")
    print(f"  Newly solved: {imp_v3['newly_solved']}, Newly timeout: {imp_v3['newly_timeout']}")
    print(f"  Time improved: {imp_v3['time_improved']}, Time regressed: {imp_v3['time_regressed']}")

    with open(os.path.join(RESULTS_DIR, "version_stats.json"), "w") as f:
        json.dump({
            'v1': stats_v1, 'v2': stats_v2, 'v3': stats_v3,
            'improvements_v2': imp_v2, 'improvements_v3': imp_v3
        }, f, indent=2)
    print(f"\nStats saved to {RESULTS_DIR}/version_stats.json")
