#!/usr/bin/env python3
import subprocess
import csv
import os
import sys
import time
from multiprocessing import Pool, cpu_count

CDCL_BIN = os.path.abspath("./src/cdcl")
MINISAT_BIN = "minisat"
DATASET_DIR = "data/dataset"
RESULTS_DIR = "data/results"
BASELINE_CSV = os.path.join(RESULTS_DIR, "minisat_baseline.csv")
os.makedirs(RESULTS_DIR, exist_ok=True)

def log(msg):
    print(msg, flush=True)

def get_cnf_info(cnf_path):
    with open(cnf_path) as f:
        for line in f:
            if line.startswith('p cnf'):
                parts = line.split()
                return int(parts[2]), int(parts[3])
    return 0, 0

def run_minisat(args):
    cnf_path, timeout = args
    bn = os.path.basename(cnf_path)
    try:
        r = subprocess.run([MINISAT_BIN, cnf_path, "/dev/null"],
                           capture_output=True, text=True, timeout=timeout)
        result = ""
        solve_time = ""
        for line in r.stdout.split("\n"):
            if line.startswith("SAT"): result = "SAT"
            elif line.startswith("UNSAT"): result = "UNSAT"
        if not result:
            if r.returncode == 10: result = "SAT"
            elif r.returncode == 20: result = "UNSAT"
        for line in r.stderr.split("\n"):
            if "CPU time" in line:
                try: solve_time = line.split(":")[1].strip().split()[0]
                except: pass
        if not solve_time:
            for line in r.stdout.split("\n"):
                if "CPU time" in line:
                    try: solve_time = line.split(":")[1].strip().split()[0]
                    except: pass
        if not result:
            result = "UNKNOWN"
        return bn, result, solve_time
    except subprocess.TimeoutExpired:
        return bn, "TIMEOUT", str(timeout)
    except Exception as e:
        return bn, "ERROR", str(e)

def run_cdcl(args):
    cnf_path, timeout, cdcl_bin = args
    bn = os.path.basename(cnf_path)
    try:
        r = subprocess.run([cdcl_bin, cnf_path], capture_output=True, text=True, timeout=timeout)
        result = ""
        solve_time = ""
        decisions = ""
        propagations = ""
        conflicts = ""
        for line in r.stdout.split("\n"):
            if line.startswith("s "):
                result = line.split()[1]
        for line in r.stderr.split("\n"):
            if "CPU time" in line:
                try: solve_time = line.split(":")[1].strip().split()[0]
                except: pass
            elif "decisions" in line:
                try: decisions = line.split(":")[1].strip().split()[0]
                except: pass
            elif "propagations" in line:
                try: propagations = line.split(":")[1].strip().split()[0]
                except: pass
            elif "conflicts" in line:
                try: conflicts = line.split(":")[1].strip().split()[0]
                except: pass
        if not result:
            result = "ERROR"
        return bn, result, solve_time, decisions, propagations, conflicts
    except subprocess.TimeoutExpired:
        return bn, "TIMEOUT", str(timeout), "-", "-", "-"
    except Exception:
        return bn, "ERROR", "-", "-", "-", "-"

def run_minisat_baseline():
    all_files = sorted([f for f in os.listdir(DATASET_DIR) if f.endswith('.cnf')])
    existing = {}
    if os.path.exists(BASELINE_CSV):
        with open(BASELINE_CSV) as f:
            for r in csv.DictReader(f):
                existing[r['filename']] = r
        files = [f for f in all_files if f not in existing or existing[f]['minisat_result'] in ('TIMEOUT', 'ERROR', 'UNKNOWN')]
        log(f"MiniSat baseline: {len(all_files)} total, {len(files)} to test (skipping {len(all_files)-len(files)})")
    else:
        files = all_files
        log(f"MiniSat baseline: testing all {len(files)} instances")

    if not files:
        log("MiniSat baseline already complete.")
        return

    tasks = [(os.path.join(DATASET_DIR, fn), 600) for fn in files]
    nworkers = min(cpu_count(), 8)
    log(f"Using {nworkers} workers for MiniSat baseline (timeout=600s)")

    results = {}
    done = 0
    start_time = time.time()

    with Pool(processes=nworkers) as pool:
        for bn, result, solve_time in pool.imap_unordered(run_minisat, tasks):
            done += 1
            results[bn] = {"minisat_result": result, "minisat_time": solve_time}
            elapsed = time.time() - start_time
            eta = elapsed / done * (len(files) - done) if done > 0 else 0
            log(f"[{done}/{len(files)}] MS: {bn[:50]} = {result} ({solve_time}s) ETA={eta:.0f}s")

    all_baseline = {}
    for fn in all_files:
        if fn in results:
            all_baseline[fn] = results[fn]
        elif fn in existing:
            all_baseline[fn] = existing[fn]
        else:
            all_baseline[fn] = {"minisat_result": "ERROR", "minisat_time": "-"}

    with open(BASELINE_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["filename", "minisat_result", "minisat_time"])
        w.writeheader()
        for fn in sorted(all_baseline.keys()):
            w.writerow({"filename": fn, **all_baseline[fn]})

    log(f"MiniSat baseline saved to {BASELINE_CSV}")

if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "full"

    if action == "minisat":
        run_minisat_baseline()
        sys.exit(0)

    if not os.path.exists(BASELINE_CSV):
        log("No MiniSat baseline found. Running MiniSat baseline first...")
        run_minisat_baseline()

    baseline = {}
    if os.path.exists(BASELINE_CSV):
        with open(BASELINE_CSV) as f:
            for r in csv.DictReader(f):
                baseline[r['filename']] = r

    all_files = sorted([f for f in os.listdir(DATASET_DIR) if f.endswith('.cnf')])

    version = sys.argv[2] if len(sys.argv) > 2 else "my"
    cdcl_bin = sys.argv[3] if len(sys.argv) > 3 else CDCL_BIN
    existing_results = {}
    my_csv_path = os.path.join(RESULTS_DIR, f"{version}_solver_out.csv")
    if action == "incremental" and os.path.exists(my_csv_path):
        with open(my_csv_path) as f:
            for r in csv.DictReader(f):
                existing_results[r['filename']] = r
        files = [f for f in all_files if f not in existing_results or existing_results[f]['result'] in ('TIMEOUT', 'ERROR', 'UNKNOWN')]
        log(f"Incremental mode: {len(all_files)} total, {len(files)} to re-test (skipping {len(all_files)-len(files)} already solved)")
    else:
        files = all_files
        log(f"Full mode: testing all {len(files)} instances")

    total = len(files)

    tasks = []
    for fn in files:
        cnf_path = os.path.join(DATASET_DIR, fn)
        timeout = 300
        tasks.append((cnf_path, timeout, cdcl_bin))

    nworkers = min(cpu_count(), 10)
    log(f"Using {nworkers} workers, timeout=300s (fixed)")

    results = {}
    done = 0
    sat_cnt = unsat_cnt = timeout_cnt = error_cnt = mismatch_cnt = 0
    start_time = time.time()

    with Pool(processes=nworkers) as pool:
        for bn, result, solve_time, decisions, propagations, conflicts in pool.imap_unordered(run_cdcl, tasks):
            done += 1
            results[bn] = {
                "result": result, "time": solve_time,
                "decisions": decisions, "propagations": propagations, "conflicts": conflicts
            }

            if result == "SATISFIABLE": sat_cnt += 1
            elif result == "UNSATISFIABLE": unsat_cnt += 1
            elif result == "TIMEOUT": timeout_cnt += 1
            else: error_cnt += 1

            br = baseline.get(bn, {})
            mr_raw = br.get("minisat_result", "?")
            mr = mr_raw
            if mr == "SAT": mr = "SATISFIABLE"
            elif mr == "UNSAT": mr = "UNSATISFIABLE"
            ms_t = br.get("minisat_time", "?")

            match_str = ""
            if result not in ("TIMEOUT", "ERROR", "UNKNOWN") and mr not in ("TIMEOUT", "ERROR", "UNKNOWN", "?"):
                if result != mr:
                    mismatch_cnt += 1
                    match_str = " *** MISMATCH ***"

            elapsed_total = time.time() - start_time
            eta = elapsed_total / done * (total - done) if done > 0 else 0

            log(f"[{done}/{total}] {bn[:50]} | CDCL={result}({solve_time}s) MS={mr}({ms_t}s){match_str} | SAT={sat_cnt} UNSAT={unsat_cnt} TO={timeout_cnt} MIS={mismatch_cnt} | ETA={eta:.0f}s")

    all_results = {}
    for fn in all_files:
        if fn in results:
            all_results[fn] = results[fn]
        elif fn in existing_results:
            all_results[fn] = existing_results[fn]
        else:
            all_results[fn] = {"result": "ERROR", "time": "-", "decisions": "-", "propagations": "-", "conflicts": "-"}

    my_fields = ["filename", "vars", "clauses", "result", "time", "decisions", "propagations", "conflicts"]
    ms_fields = ["filename", "vars", "clauses", "result", "time"]

    with open(my_csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=my_fields)
        w.writeheader()
        for fn in sorted(all_results.keys()):
            nvars, nclauses = get_cnf_info(os.path.join(DATASET_DIR, fn))
            r = all_results[fn]
            w.writerow({
                "filename": fn, "vars": nvars, "clauses": nclauses,
                "result": r["result"], "time": r["time"],
                "decisions": r.get("decisions", "-"), "propagations": r.get("propagations", "-"),
                "conflicts": r.get("conflicts", "-")
            })

    with open(os.path.join(RESULTS_DIR, "minisat_out.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ms_fields)
        w.writeheader()
        for fn in sorted(all_results.keys()):
            nvars, nclauses = get_cnf_info(os.path.join(DATASET_DIR, fn))
            br = baseline.get(fn, {"minisat_result": "ERROR", "minisat_time": "-"})
            ms_res = br.get("minisat_result", "ERROR")
            if ms_res == "SAT": ms_res = "SATISFIABLE"
            elif ms_res == "UNSAT": ms_res = "UNSATISFIABLE"
            w.writerow({
                "filename": fn, "vars": nvars, "clauses": nclauses,
                "result": ms_res, "time": br.get("minisat_time", "-")
            })

    match = mismatch = cdcl_timeout = ms_timeout = cdcl_faster = ms_faster = 0
    cdcl_times = []
    ms_times = []
    for fn in sorted(all_results.keys()):
        cr = all_results[fn].get("result", "ERROR")
        br = baseline.get(fn, {})
        mr = br.get("minisat_result", "ERROR")
        if mr == "SAT": mr = "SATISFIABLE"
        elif mr == "UNSAT": mr = "UNSATISFIABLE"
        if cr in ("TIMEOUT", "ERROR", "UNKNOWN"): cdcl_timeout += 1
        if mr in ("TIMEOUT", "ERROR", "UNKNOWN"): ms_timeout += 1
        if cr not in ("TIMEOUT", "ERROR", "UNKNOWN") and mr not in ("TIMEOUT", "ERROR", "UNKNOWN"):
            if cr == mr:
                match += 1
                try:
                    ct = float(all_results[fn]["time"])
                    mt = float(br["minisat_time"])
                    cdcl_times.append(ct)
                    ms_times.append(mt)
                    if ct < mt: cdcl_faster += 1
                    elif mt < ct: ms_faster += 1
                except: pass
            else:
                mismatch += 1
                log(f"MISMATCH: {fn}: CDCL={cr}, MiniSat={mr}")

    log(f"\n=== Final Results ===")
    log(f"Total: {len(all_results)}")
    log(f"Match: {match}, Mismatch: {mismatch}")
    log(f"CDCL timeouts: {cdcl_timeout}, MiniSat timeouts: {ms_timeout}")
    if match + mismatch > 0:
        log(f"Accuracy: {match/(match+mismatch)*100:.1f}%")
    if cdcl_times:
        cdcl_times.sort()
        ms_times.sort()
        log(f"CDCL  - Mean: {sum(cdcl_times)/len(cdcl_times):.3f}s, Median: {cdcl_times[len(cdcl_times)//2]:.3f}s")
        log(f"MiniSat - Mean: {sum(ms_times)/len(ms_times):.3f}s, Median: {ms_times[len(ms_times)//2]:.3f}s")
        log(f"CDCL faster: {cdcl_faster}, MiniSat faster: {ms_faster}")
    log(f"Results saved to {RESULTS_DIR}/")
