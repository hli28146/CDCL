#!/usr/bin/env python3
import subprocess, csv, os, sys, time
from multiprocessing import Pool, cpu_count

CDCL_BIN = os.path.abspath(sys.argv[1])
DATASET_DIR = "data/dataset"
RESULTS_DIR = "data/results"
BASELINE_CSV = os.path.join(RESULTS_DIR, "minisat_baseline.csv")
OUTPUT_CSV = os.path.join(RESULTS_DIR, sys.argv[2])

def get_cnf_info(path):
    with open(path) as f:
        for line in f:
            if line.startswith('p cnf'):
                p = line.split()
                return int(p[2]), int(p[3])
    return 0, 0

def run_one(args):
    cnf_path, timeout = args
    bn = os.path.basename(cnf_path)
    try:
        r = subprocess.run([CDCL_BIN, cnf_path], capture_output=True, text=True, timeout=timeout)
        result = ""
        solve_time = ""
        decisions = ""
        propagations = ""
        conflicts = ""
        for line in r.stdout.split("\n"):
            if line.startswith("s "): result = line.split()[1]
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
        if not result: result = "ERROR"
        return bn, result, solve_time, decisions, propagations, conflicts
    except subprocess.TimeoutExpired:
        return bn, "TIMEOUT", str(timeout), "-", "-", "-"
    except Exception:
        return bn, "ERROR", "-", "-", "-", "-"

if __name__ == "__main__":
    baseline = {}
    if os.path.exists(BASELINE_CSV):
        with open(BASELINE_CSV) as f:
            for r in csv.DictReader(f):
                baseline[r['filename']] = r

    all_files = sorted([f for f in os.listdir(DATASET_DIR) if f.endswith('.cnf')])
    
    tasks = []
    for fn in all_files:
        cnf_path = os.path.join(DATASET_DIR, fn)
        if fn in baseline:
            try:
                ms_time = float(baseline[fn]['minisat_time'])
                timeout = max(60, min(600, int(ms_time * 5) + 30))
            except:
                timeout = 120
        else:
            timeout = 120
        tasks.append((cnf_path, timeout))

    nworkers = min(cpu_count(), 10)
    print(f"Testing {len(all_files)} instances with {nworkers} workers, output={OUTPUT_CSV}", flush=True)

    results = {}
    done = 0
    sat_cnt = unsat_cnt = timeout_cnt = error_cnt = 0
    start_time = time.time()

    with Pool(processes=nworkers) as pool:
        for bn, result, solve_time, decisions, propagations, conflicts in pool.imap_unordered(run_one, tasks):
            done += 1
            results[bn] = {
                "result": result, "time": solve_time,
                "decisions": decisions, "propagations": propagations, "conflicts": conflicts
            }
            if result == "SATISFIABLE": sat_cnt += 1
            elif result == "UNSATISFIABLE": unsat_cnt += 1
            elif result == "TIMEOUT": timeout_cnt += 1
            else: error_cnt += 1

            if done % 50 == 0 or done == len(all_files):
                elapsed = time.time() - start_time
                eta = elapsed / done * (len(all_files) - done) if done > 0 else 0
                print(f"[{done}/{len(all_files)}] SAT={sat_cnt} UNSAT={unsat_cnt} TO={timeout_cnt} ERR={error_cnt} | ETA={eta:.0f}s", flush=True)

    with open(OUTPUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["filename", "vars", "clauses", "result", "time", "decisions", "propagations", "conflicts"])
        w.writeheader()
        for fn in sorted(results.keys()):
            nvars, nclauses = get_cnf_info(os.path.join(DATASET_DIR, fn))
            r = results[fn]
            w.writerow({
                "filename": fn, "vars": nvars, "clauses": nclauses,
                "result": r["result"], "time": r["time"],
                "decisions": r.get("decisions", "-"), "propagations": r.get("propagations", "-"),
                "conflicts": r.get("conflicts", "-")
            })

    print(f"Done! Results saved to {OUTPUT_CSV}", flush=True)
