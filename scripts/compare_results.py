#!/usr/bin/env python3
import csv
import sys
import os

def load_csv(path):
    with open(path) as f:
        return list(csv.DictReader(f))

def compare_results(my_csv, ms_csv):
    my_data = {r["filename"]: r for r in load_csv(my_csv)}
    ms_data = {r["filename"]: r for r in load_csv(ms_csv)}

    all_files = sorted(set(my_data.keys()) & set(ms_data.keys()))
    total = len(all_files)

    match = mismatch = timeout_err = cdcl_faster = ms_faster = 0
    cdcl_times = []
    ms_times = []
    cdcl_sat = cdcl_unsat = ms_sat = ms_unsat = 0
    mismatches = []

    for fn in all_files:
        my = my_data[fn]
        ms = ms_data[fn]
        cr = my["result"]
        mr = ms["result"]

        if cr == "SATISFIABLE": cdcl_sat += 1
        elif cr == "UNSATISFIABLE": cdcl_unsat += 1
        if mr == "SATISFIABLE" or mr == "SAT": ms_sat += 1
        elif mr == "UNSATISFIABLE" or mr == "UNSAT": ms_unsat += 1

        # Normalize result strings
        cr_norm = cr
        mr_norm = mr
        if mr_norm == "SAT": mr_norm = "SATISFIABLE"
        elif mr_norm == "UNSAT": mr_norm = "UNSATISFIABLE"

        if cr in ("TIMEOUT", "ERROR", "UNKNOWN") or mr in ("TIMEOUT", "ERROR", "UNKNOWN", "SAT", "UNSAT"):
            timeout_err += 1
            continue
        if cr_norm == mr_norm:
            match += 1
            try:
                ct, mt = float(my["time"]), float(ms["time"])
                cdcl_times.append(ct)
                ms_times.append(mt)
                if ct < mt: cdcl_faster += 1
                elif mt < ct: ms_faster += 1
            except: pass
        else:
            mismatch += 1
            mismatches.append((fn, cr, mr))

    print("=" * 60)
    print("CDCL Solver vs MiniSat Comparison Report")
    print("=" * 60)
    print(f"\nTotal instances: {total}")
    print(f"Results match: {match}")
    print(f"Results mismatch: {mismatch}")
    print(f"Timeouts/Errors: {timeout_err}")
    if match + mismatch > 0:
        print(f"Accuracy: {match/(match+mismatch)*100:.1f}%")

    print(f"\n--- CDCL Solver ---")
    print(f"  SAT: {cdcl_sat}, UNSAT: {cdcl_unsat}, Other: {total-cdcl_sat-cdcl_unsat}")
    if cdcl_times:
        cdcl_times.sort()
        print(f"  Mean time: {sum(cdcl_times)/len(cdcl_times):.3f}s")
        print(f"  Median time: {cdcl_times[len(cdcl_times)//2]:.3f}s")
        print(f"  p90: {cdcl_times[int(len(cdcl_times)*0.9)]:.3f}s")
        print(f"  p95: {cdcl_times[int(len(cdcl_times)*0.95)]:.3f}s")

    print(f"\n--- MiniSat ---")
    print(f"  SAT: {ms_sat}, UNSAT: {ms_unsat}, Other: {total-ms_sat-ms_unsat}")
    if ms_times:
        ms_times.sort()
        print(f"  Mean time: {sum(ms_times)/len(ms_times):.3f}s")
        print(f"  Median time: {ms_times[len(ms_times)//2]:.3f}s")
        print(f"  p90: {ms_times[int(len(ms_times)*0.9)]:.3f}s")
        print(f"  p95: {ms_times[int(len(ms_times)*0.95)]:.3f}s")

    print(f"\n--- Speed Comparison ---")
    print(f"  CDCL faster: {cdcl_faster}")
    print(f"  MiniSat faster: {ms_faster}")
    print(f"  Equal (within 0.01s): {match - cdcl_faster - ms_faster}")

    if mismatches:
        print(f"\n--- Mismatches ---")
        for fn, cr, mr in mismatches[:20]:
            print(f"  {fn}: CDCL={cr}, MiniSat={mr}")

if __name__ == "__main__":
    results_dir = "data/results"
    my_csv = os.path.join(results_dir, "my_solver_out.csv")
    ms_csv = os.path.join(results_dir, "minisat_out.csv")

    if len(sys.argv) >= 3:
        my_csv = sys.argv[1]
        ms_csv = sys.argv[2]

    compare_results(my_csv, ms_csv)
