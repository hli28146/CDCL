import random
import os
import sys

def generate_random_cnf(n_vars, n_clauses, k_min=3, k_max=5, seed=None):
    if seed is not None:
        random.seed(seed)
    lines = [f"p cnf {n_vars} {n_clauses}"]
    for _ in range(n_clauses):
        k = random.randint(k_min, k_max)
        clause = []
        used = set()
        for _ in range(k):
            v = random.randint(1, n_vars)
            while v in used:
                v = random.randint(1, n_vars)
            used.add(v)
            s = random.choice([1, -1])
            clause.append(v * s)
        lines.append(" ".join(map(str, clause)) + " 0")
    return "\n".join(lines)

def generate_structured_cnf(n, seed=None):
    if seed is not None:
        random.seed(seed)
    clauses = []
    for i in range(n):
        for j in range(i+1, n):
            if random.random() < 0.3:
                v1 = i + 1
                v2 = j + 1
                s1 = random.choice([1, -1])
                s2 = random.choice([1, -1])
                v3 = random.randint(1, n)
                s3 = random.choice([1, -1])
                clauses.append(f"{s1*v1} {s2*v2} {s3*v3} 0")
    header = f"p cnf {n} {len(clauses)}"
    return header + "\n" + "\n".join(clauses)

def generate_pigeonhole_cnf(n):
    clauses = []
    for i in range(n):
        clause = " ".join(str(i * n + j + 1) for j in range(n))
        clauses.append(clause + " 0")
    for j in range(n):
        for i1 in range(n):
            for i2 in range(i1+1, n):
                clauses.append(f"{-(i1*n+j+1)} {-(i2*n+j+1)} 0")
    for i in range(n):
        for j1 in range(n):
            for j2 in range(j1+1, n):
                clauses.append(f"{-(i*n+j1+1)} {-(i*n+j2+1)} 0")
    n_vars = n * n
    header = f"p cnf {n_vars} {len(clauses)}"
    return header + "\n" + "\n".join(clauses)

def generate_xor_cnf(n, seed=None):
    if seed is not None:
        random.seed(seed)
    clauses = []
    for _ in range(n * 2):
        vs = random.sample(range(1, n+1), min(3, n))
        s = [random.choice([1, -1]) for _ in vs]
        clauses.append(" ".join(f"{s[i]*vs[i]}" for i in range(len(vs))) + " 0")
        s2 = [random.choice([1, -1]) for _ in vs]
        clauses.append(" ".join(f"{s2[i]*vs[i]}" for i in range(len(vs))) + " 0")
    header = f"p cnf {n} {len(clauses)}"
    return header + "\n" + "\n".join(clauses)

out_dir = sys.argv[1] if len(sys.argv) > 1 else "."
os.makedirs(out_dir, exist_ok=True)

count = 0

configs = [
    (20, 85), (30, 130), (40, 175), (50, 220),
    (60, 260), (75, 325), (100, 430), (120, 520),
    (150, 650), (200, 860), (250, 1075), (300, 1290),
    (400, 1720), (500, 2150),
]

for i in range(70):
    n_vars, n_clauses = configs[i % len(configs)]
    cnf = generate_random_cnf(n_vars, n_clauses, seed=1000+i)
    fname = os.path.join(out_dir, f"random_{i:04d}_{n_vars}v_{n_clauses}c.cnf")
    with open(fname, "w") as f:
        f.write(cnf)
    count += 1

for i in range(200):
    n_vars = random.choice([15, 20, 25, 30, 35, 40, 50, 60, 75, 100])
    ratio = random.uniform(3.5, 5.0)
    n_clauses = int(n_vars * ratio)
    cnf = generate_random_cnf(n_vars, n_clauses, seed=2000+i)
    fname = os.path.join(out_dir, f"random_mixed_{i:04d}_{n_vars}v.cnf")
    with open(fname, "w") as f:
        f.write(cnf)
    count += 1

for i in range(200):
    n_vars = random.choice([100, 150, 200, 300, 400, 500, 750, 1000])
    ratio = random.uniform(3.8, 4.5)
    n_clauses = int(n_vars * ratio)
    cnf = generate_random_cnf(n_vars, n_clauses, seed=3000+i)
    fname = os.path.join(out_dir, f"random_large_{i:04d}_{n_vars}v.cnf")
    with open(fname, "w") as f:
        f.write(cnf)
    count += 1

for i in range(100):
    n = random.choice([5, 6, 7, 8, 10, 12, 15, 20, 25, 30])
    cnf = generate_structured_cnf(n, seed=4000+i)
    fname = os.path.join(out_dir, f"structured_{i:04d}_{n}v.cnf")
    with open(fname, "w") as f:
        f.write(cnf)
    count += 1

for i in range(50):
    n = random.choice([3, 4, 5, 6, 7, 8])
    cnf = generate_pigeonhole_cnf(n)
    fname = os.path.join(out_dir, f"pigeonhole_{i:04d}_{n}v.cnf")
    with open(fname, "w") as f:
        f.write(cnf)
    count += 1

for i in range(100):
    n = random.choice([20, 30, 40, 50, 60, 75, 100])
    cnf = generate_xor_cnf(n, seed=5000+i)
    fname = os.path.join(out_dir, f"xor_{i:04d}_{n}v.cnf")
    with open(fname, "w") as f:
        f.write(cnf)
    count += 1

for i in range(250):
    n_vars = random.choice([30, 50, 75, 100, 150, 200, 300, 500, 750])
    k = random.choice([2, 3, 4, 5])
    ratio = random.uniform(3.0, 6.0)
    n_clauses = int(n_vars * ratio)
    cnf = generate_random_cnf(n_vars, n_clauses, k_min=k, k_max=k, seed=6000+i)
    fname = os.path.join(out_dir, f"random_k{k}_{i:04d}_{n_vars}v.cnf")
    with open(fname, "w") as f:
        f.write(cnf)
    count += 1

print(f"Generated {count} CNF files in {out_dir}")
