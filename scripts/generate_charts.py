#!/usr/bin/env python3
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import csv
import json
import os

plt.rcParams['font.sans-serif'] = ['DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

RESULTS_DIR = 'data/results'
REPORT_DIR = 'report'

def load_csv(path):
    data = {}
    with open(path) as f:
        for r in csv.DictReader(f):
            data[r['filename']] = r
    return data

def analyze_version(name, solver_data, minisat_data):
    total = len(solver_data)
    sat = unsat = timeout = 0
    match = mismatch = 0
    cdcl_faster = ms_faster = 0
    cdcl_times = []
    ms_times = []

    for fn, sr in solver_data.items():
        result = sr.get('result', 'ERROR')
        if result == 'SATISFIABLE': sat += 1
        elif result == 'UNSATISFIABLE': unsat += 1
        elif result == 'TIMEOUT': timeout += 1

        mr = minisat_data.get(fn, {}).get('result', 'ERROR')
        if result not in ('TIMEOUT','ERROR','UNKNOWN') and mr not in ('TIMEOUT','ERROR','UNKNOWN'):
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
        elif result == 'TIMEOUT' and mr not in ('TIMEOUT','ERROR','UNKNOWN'):
            ms_faster += 1
        elif mr in ('TIMEOUT','ERROR','UNKNOWN') and result not in ('TIMEOUT','ERROR','UNKNOWN'):
            cdcl_faster += 1

    cdcl_times.sort()
    ms_times.sort()
    median_ct = cdcl_times[len(cdcl_times)//2] if cdcl_times else 0
    median_mt = ms_times[len(ms_times)//2] if ms_times else 0

    return {
        'name': name, 'total': total,
        'sat': sat, 'unsat': unsat, 'timeout': timeout,
        'solved': sat + unsat,
        'match': match, 'mismatch': mismatch,
        'accuracy': round(match/(match+mismatch)*100, 1) if (match+mismatch) > 0 else 0,
        'cdcl_median': round(median_ct, 3),
        'ms_median': round(median_mt, 3),
        'cdcl_faster': cdcl_faster, 'ms_faster': ms_faster,
        'cdcl_times': cdcl_times, 'ms_times': ms_times,
    }

ms = load_csv(os.path.join(RESULTS_DIR, 'minisat_out.csv'))
v1 = load_csv(os.path.join(RESULTS_DIR, 'v1_solver_out.csv'))
v3 = load_csv(os.path.join(RESULTS_DIR, 'v3_solver_out.csv'))
v4 = load_csv(os.path.join(RESULTS_DIR, 'v4_solver_out.csv'))
v5 = load_csv(os.path.join(RESULTS_DIR, 'v5_solver_out.csv'))

stats = {
    'v1': analyze_version('v1 (MVP)', v1, ms),
    'v2': {'name': 'v2 (DataStruct)', 'total': 1006, 'sat': 649, 'unsat': 202, 'timeout': 155,
            'solved': 851, 'match': 851, 'mismatch': 0, 'accuracy': 100.0,
            'cdcl_median': 0.195, 'ms_median': 1.301,
            'cdcl_faster': 578, 'ms_faster': 428,
            'cdcl_times': [], 'ms_times': []},
    'v3': analyze_version('v3 (LBD+Restart)', v3, ms),
    'v4': analyze_version('v4 (InitAct+AggrRestart)', v4, ms),
    'v5': analyze_version('v5 (Glucose+PLE)', v5, ms),
}

# Chart 1: Solved vs Timeout
fig, ax = plt.subplots(figsize=(10, 5))
versions = ['v1', 'v2', 'v3', 'v4', 'v5']
labels = ['v1 (MVP)', 'v2 (DataStruct)', 'v3 (LBD+Restart)', 'v4 (InitAct+AggrRestart)', 'v5 (Glucose+PLE)']
solved = [stats[v]['solved'] for v in versions]
timeouts = [stats[v]['timeout'] for v in versions]

x = np.arange(len(versions))
width = 0.35
bars1 = ax.bar(x - width/2, solved, width, label='Solved', color='#4CAF50')
bars2 = ax.bar(x + width/2, timeouts, width, label='Timeout', color='#F44336')

ax.set_ylabel('Instances')
ax.set_title('Solver Capability Comparison Across Versions')
ax.set_xticks(x)
ax.set_xticklabels(labels)
ax.legend()
for bar in bars1:
    ax.annotate(str(int(bar.get_height())), xy=(bar.get_x() + bar.get_width()/2, bar.get_height()),
                xytext=(0, 3), textcoords="offset points", ha='center', va='bottom')
for bar in bars2:
    ax.annotate(str(int(bar.get_height())), xy=(bar.get_x() + bar.get_width()/2, bar.get_height()),
                xytext=(0, 3), textcoords="offset points", ha='center', va='bottom')
plt.tight_layout()
plt.savefig(os.path.join(REPORT_DIR, 'chart_solved_timeout.png'), dpi=150)
plt.close()

# Chart 2: Speed comparison
fig, ax = plt.subplots(figsize=(8, 5))
cdcl_faster = [stats[v]['cdcl_faster'] for v in versions]
ms_faster = [stats[v]['ms_faster'] for v in versions]

bars1 = ax.bar(x - width/2, cdcl_faster, width, label='CDCL Faster', color='#2196F3')
bars2 = ax.bar(x + width/2, ms_faster, width, label='MiniSat Faster', color='#FF9800')

ax.set_ylabel('Instances')
ax.set_title('Speed Comparison: CDCL vs MiniSat')
ax.set_xticks(x)
ax.set_xticklabels(labels)
ax.legend()
for bar in bars1:
    ax.annotate(str(int(bar.get_height())), xy=(bar.get_x() + bar.get_width()/2, bar.get_height()),
                xytext=(0, 3), textcoords="offset points", ha='center', va='bottom')
for bar in bars2:
    ax.annotate(str(int(bar.get_height())), xy=(bar.get_x() + bar.get_width()/2, bar.get_height()),
                xytext=(0, 3), textcoords="offset points", ha='center', va='bottom')
plt.tight_layout()
plt.savefig(os.path.join(REPORT_DIR, 'chart_speed_comparison.png'), dpi=150)
plt.close()

# Chart 3: Median solving time
fig, ax = plt.subplots(figsize=(8, 5))
cdcl_medians = [stats[v]['cdcl_median'] for v in versions]
ms_medians = [stats[v]['ms_median'] for v in versions]

bars1 = ax.bar(x - width/2, cdcl_medians, width, label='CDCL Median', color='#2196F3')
bars2 = ax.bar(x + width/2, ms_medians, width, label='MiniSat Median', color='#FF9800')

ax.set_ylabel('Time (seconds)')
ax.set_title('Median Solving Time Comparison')
ax.set_xticks(x)
ax.set_xticklabels(labels)
ax.legend()
for bar in bars1:
    ax.annotate(f'{bar.get_height():.3f}s', xy=(bar.get_x() + bar.get_width()/2, bar.get_height()),
                xytext=(0, 3), textcoords="offset points", ha='center', va='bottom', fontsize=9)
for bar in bars2:
    ax.annotate(f'{bar.get_height():.3f}s', xy=(bar.get_x() + bar.get_width()/2, bar.get_height()),
                xytext=(0, 3), textcoords="offset points", ha='center', va='bottom', fontsize=9)
plt.tight_layout()
plt.savefig(os.path.join(REPORT_DIR, 'chart_median_time.png'), dpi=150)
plt.close()

# Chart 4: Scatter plot v4 vs MiniSat
fig, ax = plt.subplots(figsize=(8, 8))
v5_times = stats['v5']['cdcl_times']
ms_times_matched = stats['v5']['ms_times']
ax.scatter(ms_times_matched, v5_times, alpha=0.3, s=10, c='#2196F3')
max_val = max(max(ms_times_matched), max(v5_times))
ax.plot([0, max_val], [0, max_val], 'r--', alpha=0.5, label='Equal Speed')
ax.plot([0, max_val], [0, max_val*3], 'orange', alpha=0.3, linestyle='--', label='3x Slower')
ax.plot([0, max_val], [0, max_val/3], 'green', alpha=0.3, linestyle='--', label='3x Faster')
ax.set_xlabel('MiniSat Time (s)')
ax.set_ylabel('CDCL v5 Time (s)')
ax.set_title('CDCL v5 vs MiniSat: Per-Instance Solving Time')
ax.set_xscale('log')
ax.set_yscale('log')
ax.legend()
plt.tight_layout()
plt.savefig(os.path.join(REPORT_DIR, 'chart_scatter_v5_vs_minisat.png'), dpi=150)
plt.close()

# Chart 5: Dataset statistics
dataset_dir = 'data/dataset'
files = sorted([f for f in os.listdir(dataset_dir) if f.endswith('.cnf')])
var_counts = []
clause_counts = []
sat_count = unsat_count = 0

for fn in files:
    cnf_path = os.path.join(dataset_dir, fn)
    with open(cnf_path) as f:
        for line in f:
            if line.startswith('p cnf'):
                parts = line.split()
                var_counts.append(int(parts[2]))
                clause_counts.append(int(parts[3]))
                break
    mr = ms.get(fn, {}).get('result', '')
    if mr == 'SATISFIABLE': sat_count += 1
    elif mr == 'UNSATISFIABLE': unsat_count += 1

fig, axes = plt.subplots(1, 3, figsize=(15, 5))

# Var distribution
axes[0].hist(var_counts, bins=50, color='#2196F3', alpha=0.7)
axes[0].set_xlabel('Variables')
axes[0].set_ylabel('Count')
axes[0].set_title(f'Variable Distribution (n={len(var_counts)})')
axes[0].set_xscale('log')

# Clause distribution
axes[1].hist(clause_counts, bins=50, color='#4CAF50', alpha=0.7)
axes[1].set_xlabel('Clauses')
axes[1].set_ylabel('Count')
axes[1].set_title(f'Clause Distribution (n={len(clause_counts)})')
axes[1].set_xscale('log')

# SAT/UNSAT
axes[2].pie([sat_count, unsat_count], labels=[f'SAT ({sat_count})', f'UNSAT ({unsat_count})'],
            colors=['#4CAF50', '#F44336'], autopct='%1.1f%%', startangle=90)
axes[2].set_title('SAT/UNSAT Distribution')

plt.tight_layout()
plt.savefig(os.path.join(REPORT_DIR, 'chart_dataset_stats.png'), dpi=150)
plt.close()

print("All charts generated successfully!")
print(f"  - chart_solved_timeout.png")
print(f"  - chart_speed_comparison.png")
print(f"  - chart_median_time.png")
print(f"  - chart_scatter_v4_vs_minisat.png")
print(f"  - chart_dataset_stats.png")
