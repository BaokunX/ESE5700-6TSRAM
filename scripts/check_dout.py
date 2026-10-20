#!/usr/bin/env python3
"""
Pass/fail checker for 2.5. Compares DOUT<3:0> from a ViVA CSV export against expected.csv.

Export from ViVA: plot /DOUT<0> /DOUT<1> /DOUT<2> /DOUT<3> (tran), then
File -> Save -> CSV. Column headers look like "/DOUT<0> X", "/DOUT<0> Y", ...

Usage:
  python3 check_dout.py dout.csv stim_1n/expected.csv [--vdd 0.8]
Prints a per-read table and the pass/fail summary for tests (i), (ii), (iii);
also writes passfail.csv next to the input CSV.
"""
import sys, csv, re, argparse, bisect, os

def load_wave(path):
    with open(path) as f:
        rows = list(csv.reader(f))
    hdr = rows[0]
    waves = {}
    for j, h in enumerate(hdr):
        m = re.search(r"DOUT\\?<(\d)\\?>.*\bX\b", h)
        if m:
            b = int(m.group(1))
            xs, ys = [], []
            for r in rows[1:]:
                if j + 1 < len(r) and r[j] and r[j + 1]:
                    xs.append(float(r[j])); ys.append(float(r[j + 1]))
            waves[b] = (xs, ys)
    if len(waves) != 4:
        sys.exit(f"found DOUT bits {sorted(waves)} in {path}; need <0>..<3>")
    return waves

def sample(w, t):
    xs, ys = w
    i = bisect.bisect_left(xs, t)
    if i <= 0: return ys[0]
    if i >= len(xs): return ys[-1]
    x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
    return y0 + (y1 - y0) * (t - x0) / (x1 - x0) if x1 > x0 else y1

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wave_csv"); ap.add_argument("expected_csv")
    ap.add_argument("--vdd", type=float, default=0.8)
    a = ap.parse_args()
    waves = load_wave(a.wave_csv)
    thr = a.vdd / 2

    out_rows, summary = [], {}
    with open(a.expected_csv) as f:
        for r in csv.DictReader(f):
            if r["op"] != "R": continue
            t = float(r["t_sample"])
            bits = [1 if sample(waves[b], t) > thr else 0 for b in range(4)]
            got = "".join(str(bits[b]) for b in (3, 2, 1, 0))
            ok = got == r["data_bin"]
            summary.setdefault(r["test"], [0, 0])
            summary[r["test"]][0 if ok else 1] += 1
            out_rows.append([r["cycle"], r["test"], r["addr"], r["data_bin"], got, "PASS" if ok else "FAIL"])

    print(f"{'cyc':>4} {'test':>4} {'addr':>4} {'exp':>5} {'got':>5}  result")
    for row in out_rows:
        print(f"{row[0]:>4} {row[1]:>4} {row[2]:>4} {row[3]:>5} {row[4]:>5}  {row[5]}")
    print()
    for t in ("i", "ii", "iii"):
        if t in summary:
            p, fl = summary[t]
            print(f"test ({t}): {p} pass, {fl} fail")
    out = os.path.join(os.path.dirname(os.path.abspath(a.wave_csv)), "passfail.csv")
    with open(out, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["cycle", "test", "addr", "expected", "read", "result"]); w.writerows(out_rows)
    print(f"\nwrote {out}")

if __name__ == "__main__":
    main()
