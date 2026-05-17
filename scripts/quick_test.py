#!/usr/bin/env python3
import subprocess, csv, os, sys, time, random
from multiprocessing import Pool, cpu_count

CDCL_BIN = os.path.abspath("./src/cdcl_v11")
MINISAT_BIN = "minisat"
DATASET_DIR = "data/dataset"
RESULTS_DIR = "data/results"
BASELINE_CSV = os.path.join(RESULTS_DIR, "minisat_baseline.csv")

def get_cnf_info(path):
    with open(path) as f:
        for line in f:
            if line.startswith('p cnf'):
                p = line.split()
                return int(p[2]), int(p[3])
    return 0, 0

def run_one(args):
    cnf_path, solver, timeout = args
    bn = os.path.basename(cnf_path)
    try:
        if solver == "cdcl":
            r = subprocess.run([CDCL_BIN, cnf_path], capture_output=True, text=True, timeout=timeout)
            result = ""
            solve_time = ""
            for line in r.stdout.split("\n"):
                if line.startswith("s "): result = line.split()[1]
            for line in r.stderr.split("\n"):
                if "CPU time" in line:
                    try: solve_time = line.split(":")[1].strip().split()[0]
                    except: pass
            if not result: result = "ERROR"
            return bn, "cdcl", result, solve_time
        else:
            r = subprocess.run([MINISAT_BIN, cnf_path, "/dev/null"], capture_output=True, text=True, timeout=timeout)
            result = ""
            solve_time = ""
            if r.returncode == 10: result = "SAT"
            elif r.returncode == 20: result = "UNSAT"
            for line in r.stderr.split("\n"):
                if "CPU time" in line:
                    try: solve_time = line.split(":")[1].strip().split()[0]
                    except: pass
            if not result:
                for line in r.stdout.split("\n"):
                    if "SATISFIABLE" in line: result = "SAT" if line.startswith("SAT") else "UNSAT"
            if not result: result = "UNKNOWN"
            return bn, "minisat", result, solve_time
    except subprocess.TimeoutExpired:
        return bn, solver, "TIMEOUT", str(timeout)
    except Exception as e:
        return bn, solver, "ERROR", str(e)

def select_sample(n=50, seed=42):
    random.seed(seed)
    all_files = sorted([f for f in os.listdir(DATASET_DIR) if f.endswith('.cnf')])
    
    baseline = {}
    if os.path.exists(BASELINE_CSV):
        with open(BASELINE_CSV) as f:
            for r in csv.DictReader(f):
                baseline[r['filename']] = r
    
    easy, medium, hard = [], [], []
    for fn in all_files:
        mr = baseline.get(fn, {}).get('minisat_result', '')
        try: mt = float(baseline.get(fn, {}).get('minisat_time', 999))
        except: mt = 999
        if mt < 1: easy.append(fn)
        elif mt < 10: medium.append(fn)
        elif mt < 120: hard.append(fn)
    
    ne = min(15, len(easy))
    nm = min(15, len(medium))
    nh = min(20, len(hard))
    
    sample = random.sample(easy, ne) + random.sample(medium, nm) + random.sample(hard, nh)
    return sample

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    timeout_val = int(sys.argv[2]) if len(sys.argv) > 2 else 120
    
    sample = select_sample(n)
    print(f"Sample: {len(sample)} instances (timeout={timeout_val}s)", flush=True)
    
    tasks = []
    for fn in sample:
        path = os.path.join(DATASET_DIR, fn)
        tasks.append((path, "cdcl", timeout_val))
        tasks.append((path, "minisat", timeout_val))
    
    results = {}
    nworkers = min(cpu_count(), 10)
    start = time.time()
    
    with Pool(processes=nworkers) as pool:
        for bn, solver, result, solve_time in pool.imap_unordered(run_one, tasks):
            if bn not in results: results[bn] = {}
            results[bn][solver] = (result, solve_time)
    
    elapsed = time.time() - start
    
    cdcl_sat = cdcl_unsat = cdcl_to = cdcl_err = 0
    ms_sat = ms_unsat = ms_to = 0
    match = mismatch = 0
    cdcl_faster = ms_faster = 0
    cdcl_times = []
    ms_times = []
    
    print(f"\n{'Filename':<55} {'CDCL':>8} {'MS':>8} {'CDCL_t':>8} {'MS_t':>8} {'Win':>5}")
    print("-" * 95)
    
    for fn in sorted(results.keys()):
        cr, ct = results[fn].get('cdcl', ('ERROR', '-'))
        mr, mt = results[fn].get('minisat', ('ERROR', '-'))
        
        if cr == 'SATISFIABLE': cdcl_sat += 1
        elif cr == 'UNSATISFIABLE': cdcl_unsat += 1
        elif cr == 'TIMEOUT': cdcl_to += 1
        else: cdcl_err += 1
        
        if mr == 'SAT': ms_sat += 1
        elif mr == 'UNSAT': ms_unsat += 1
        elif mr == 'TIMEOUT': ms_to += 1
        
        win = ""
        if cr not in ('TIMEOUT', 'ERROR') and mr not in ('TIMEOUT', 'ERROR', 'UNKNOWN'):
            if cr == 'SATISFIABLE' and mr == 'SAT' or cr == 'UNSATISFIABLE' and mr == 'UNSAT':
                match += 1
                try:
                    ctf = float(ct)
                    mtf = float(mt)
                    cdcl_times.append(ctf)
                    ms_times.append(mtf)
                    if ctf < mtf: cdcl_faster += 1; win = "CDCL"
                    elif mtf < ctf: ms_faster += 1; win = "MS"
                    else: win = "="
                except: pass
            else:
                mismatch += 1
                win = "MISMATCH!"
        
        cr_short = cr[:3] if cr else "?"
        mr_short = mr[:3] if mr else "?"
        print(f"{fn[:55]:<55} {cr_short:>8} {mr_short:>8} {ct:>8} {mt:>8} {win:>5}")
    
    print(f"\n=== Summary ({elapsed:.1f}s) ===")
    print(f"CDCL: SAT={cdcl_sat} UNSAT={cdcl_unsat} TO={cdcl_to} ERR={cdcl_err}")
    print(f"MS:   SAT={ms_sat} UNSAT={ms_unsat} TO={ms_to}")
    print(f"Match={match} Mismatch={mismatch} CDCL_faster={cdcl_faster} MS_faster={ms_faster}")
    if cdcl_times:
        cdcl_times.sort()
        ms_times.sort()
        print(f"CDCL  median={cdcl_times[len(cdcl_times)//2]:.3f}s mean={sum(cdcl_times)/len(cdcl_times):.3f}s")
        print(f"MS    median={ms_times[len(ms_times)//2]:.3f}s mean={sum(ms_times)/len(ms_times):.3f}s")
        print(f"Speed ratio: {sum(cdcl_times)/sum(ms_times):.2f}x")
