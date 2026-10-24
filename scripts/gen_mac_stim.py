#!/usr/bin/env python3
"""
ESE 5700 Part 3 stimulus generator (MAC unit: two 16x4 SRAMs + datapath + sequencer).

Writes one PWL file per input for a Spectre vpwlf source, plus expected.csv for check_mac.py.
Inputs: CLK, RST, START, WE_W, WE_X, ADDR<3:0>, DIN<3:0>   (13 files)

Per test (A, B, C):
  * 16 load cycles writing W[0..15]  (WE_W = 1, ADDR = i, DIN = W[i])
  * 16 load cycles writing X[0..15]  (WE_X = 1)
  * 1 cycle with START = 1
  * --wait idle cycles (START = 0, no writes) for the dot product to finish
The run starts with --rst cycles of RST = 1.

Timing (same convention as Part 2): cycle n has its rising edge at (n+1)*T; inputs change
at (n+1)*T - T/2, i.e. half a period of setup and hold. Inputs are sampled on the rising edge.

Usage:
  python3 gen_mac_stim.py --T 2n --out stim_mac            # tests A, B, C back to back
  python3 gen_mac_stim.py --T 1.3n --tests A --out stim_A
"""
import argparse, os, csv

TESTS = {
    "A": ([3, 12, 7, 0, 15, 9, 1, 14, 6, 11, 2, 13, 8, 5, 10, 4],
          [9, 2, 15, 7, 4, 12, 0, 11, 13, 1, 8, 6, 3, 14, 5, 10]),
    "B": ([15] * 16, [15] * 16),
    "C": ([5, 10] * 8, [10, 5] * 8),
}

def parse_time(s):
    s = s.strip().lower(); mult = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6}
    return float(s[:-1]) * mult[s[-1]] if s[-1] in mult else float(s)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--T", default="2n")
    ap.add_argument("--vdd", type=float, default=0.8)
    ap.add_argument("--tr", default="20p")
    ap.add_argument("--tests", default="ABC")
    ap.add_argument("--rst", type=int, default=2, help="initial RST cycles")
    ap.add_argument("--wait", type=int, default=24, help="idle cycles after START (spec: <= 20 to DONE)")
    ap.add_argument("--out", default="stim_mac")
    a = ap.parse_args()
    T, tr, V = parse_time(a.T), parse_time(a.tr), a.vdd

    cyc = []      # dict per cycle
    blank = dict(RST=0, START=0, WE_W=0, WE_X=0, ADDR=0, DIN=0)
    for _ in range(a.rst):
        c = dict(blank); c["RST"] = 1; cyc.append(c)
    exp = []
    for name in a.tests:
        W, X = TESTS[name]
        for i in range(16):
            c = dict(blank); c.update(WE_W=1, ADDR=i, DIN=W[i]); cyc.append(c)
        for i in range(16):
            c = dict(blank); c.update(WE_X=1, ADDR=i, DIN=X[i]); cyc.append(c)
        k_start = len(cyc)
        c = dict(blank); c["START"] = 1; cyc.append(c)
        for _ in range(a.wait):
            cyc.append(dict(blank))
        acc = sum(w * x for w, x in zip(W, X))
        exp.append([name, k_start, (k_start + 1) * T, (len(cyc) + 1) * T, acc, format(acc, "012b")])

    n = len(cyc)
    os.makedirs(a.out, exist_ok=True)
    def dump(nm, pts):
        with open(os.path.join(a.out, f"pwl_{nm}.txt"), "w") as f:
            for t, v in pts: f.write(f"{t:.6e} {v:.4f}\n")
    clk = [(0.0, 0.0)]
    for k in range(n + 2):
        tr0 = (k + 1) * T
        clk += [(tr0 - tr / 2, 0), (tr0 + tr / 2, V), (tr0 + T / 2 - tr / 2, V), (tr0 + T / 2 + tr / 2, 0)]
    dump("CLK", clk)
    def step(vals):
        w = [(0.0, vals[0] * V)]; prev = vals[0]
        for k, v in enumerate(vals[1:], 1):
            if v != prev:
                t = (k + 1) * T - T / 2
                w += [(t - tr / 2, prev * V), (t + tr / 2, v * V)]; prev = v
        return w
    for s in ("RST", "START", "WE_W", "WE_X"):
        dump(s, step([c[s] for c in cyc]))
    for i in range(4):
        dump(f"ADDR{i}", step([(c["ADDR"] >> i) & 1 for c in cyc]))
        dump(f"DIN{i}", step([(c["DIN"] >> i) & 1 for c in cyc]))
    with open(os.path.join(a.out, "expected.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["test", "start_cycle", "t_start_edge", "t_window_end", "acc", "acc_bin"])
        for e in exp:
            w.writerow([e[0], e[1], f"{e[2]:.6e}", f"{e[3]:.6e}", e[4], e[5]])
    t_stop = (n + 2) * T
    with open(os.path.join(a.out, "README.txt"), "w") as f:
        f.write(f"T = {T:.3e} s, {n} cycles, stop = {t_stop:.3e} s\n")
        f.write("13 vpwlf sources: CLK RST START WE_W WE_X ADDR0..3 DIN0..3 (bit 0 = LSB)\n")
        for e in exp:
            f.write(f"Test {e[0]}: START sampled at {e[2]:.4e} s, expected ACC = {e[4]} (0x{e[4]:03X})\n")
    print(f"{n} cycles, T = {T*1e9:.3f} ns, tran stop = {t_stop*1e9:.2f} ns -> {a.out}/")
    for e in exp:
        print(f"  Test {e[0]}: START edge at {e[2]*1e9:.2f} ns, expected ACC = {e[4]} (0x{e[4]:03X})")

if __name__ == "__main__":
    main()
