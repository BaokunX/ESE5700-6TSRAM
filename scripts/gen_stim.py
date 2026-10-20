#!/usr/bin/env python3
"""
ESE 5700 Part 2.5 stimulus generator (16x4 SRAM macro).

Writes one PWL file per input (CLK, WE, ADDR<3:0>, DIN<3:0>) for a Spectre
`vsource type=pwl file="..."` and an expected-read table for check_dout.py.

Assumptions (edit the CLI flags if your macro differs):
  * inputs are captured on the RISING edge of CLK
  * WE = 1 -> write, WE = 0 -> read
  * cycle n's rising edge is at t = (n+1)*T; its inputs change at (n+1)*T - T/2,
    i.e. half a period of setup and half a period of hold
  * DOUT is sampled at (n+1)*T + frac*T (default frac = 0.9, just before the next edge)

Sequence (2.5):
  (i)   write checkerboard to all 16 rows (even rows 0101, odd rows 1010), read all 16
  (ii)  write the complement to all 16 rows, read all 16
  (iii) for each worst-case row: write the opposite value, then read it in the very next cycle

Usage:
  python3 gen_stim.py --T 1n --vdd 0.8 --out stim_1n
  python3 gen_stim.py --T 1.25n --mode write_power --out pw_write   (also read_power, standby)
"""
import argparse, os, csv

def parse_time(s):
    s = s.strip().lower()
    mult = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6}
    if s[-1] in mult:
        return float(s[:-1]) * mult[s[-1]]
    return float(s)

def build_ops(worst_rows):
    ops = []  # (op, addr, data)
    cb = lambda r: 0b0101 if r % 2 == 0 else 0b1010
    for r in range(16): ops.append(("W", r, cb(r)))           # (i) write
    for r in range(16): ops.append(("R", r, cb(r)))           # (i) read
    for r in range(16): ops.append(("W", r, cb(r) ^ 0xF))     # (ii) write complement
    for r in range(16): ops.append(("R", r, cb(r) ^ 0xF))     # (ii) read
    for r in worst_rows:                                      # (iii) write-then-read
        new = cb(r)                                           # row currently holds ~cb(r)
        ops.append(("W", r, new))
        ops.append(("R", r, new))
    return ops

def build_power_ops(mode):
    """Returns (ops, (first_cycle, last_cycle_exclusive)) of the power-measurement window."""
    cb = lambda r: 0b0101 if r % 2 == 0 else 0b1010
    if mode == "write_power":            # all 0s then all 1s, pair repeated 4 times
        ops = []
        for _ in range(4):
            ops += [("W", r, 0x0) for r in range(16)]
            ops += [("W", r, 0xF) for r in range(16)]
        return ops, (0, len(ops))
    if mode == "read_power":             # preload checkerboard, then measure the read sweep only
        ops = [("W", r, cb(r)) for r in range(16)] + [("R", r, cb(r)) for r in range(16)]
        return ops, (16, 32)
    if mode == "standby":                # CLK running, inputs static (WE=0, ADDR=0)
        ops = [("W", 0, 0x5)] + [("I", 0, 0x5)] * 16
        return ops, (1, 17)
    raise SystemExit(f"unknown mode {mode}")

def bit(v, i): return (v >> i) & 1

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--T", default="1n", help="clock period, e.g. 1n, 800p")
    ap.add_argument("--vdd", type=float, default=0.8)
    ap.add_argument("--tr", default="20p", help="edge time of the ideal sources")
    ap.add_argument("--frac", type=float, default=0.9, help="DOUT sample point as fraction of cycle")
    ap.add_argument("--worst-rows", default="0,15")
    ap.add_argument("--out", default="stim")
    ap.add_argument("--mode", default="verify", choices=["verify", "write_power", "read_power", "standby"])
    a = ap.parse_args()

    T, tr, V = parse_time(a.T), parse_time(a.tr), a.vdd
    worst = [int(x) for x in a.worst_rows.split(",") if x != ""]
    win = None
    if a.mode == "verify":
        ops = build_ops(worst)
    else:
        ops, win = build_power_ops(a.mode)
    n = len(ops)
    os.makedirs(a.out, exist_ok=True)

    # ---- CLK: 50% duty, first rising edge at t = T (cycle 0)
    clk = [(0.0, 0.0)]
    for k in range(n + 2):
        t_rise = (k + 1) * T
        t_fall = t_rise + T / 2
        clk += [(t_rise - tr / 2, 0.0), (t_rise + tr / 2, V), (t_fall - tr / 2, V), (t_fall + tr / 2, 0.0)]

    # ---- data-type inputs change at (n+1)*T - T/2
    def step_wave(values):
        w = [(0.0, values[0] * V)]
        prev = values[0]
        for k, v in enumerate(values):
            if k == 0: continue
            if v != prev:
                t = (k + 1) * T - T / 2
                w += [(t - tr / 2, prev * V), (t + tr / 2, v * V)]
                prev = v
        return w

    sig = {"WE": [1 if op == "W" else 0 for op, _, _ in ops]}   # "I" (idle) = WE 0
    for i in range(4):
        sig[f"ADDR{i}"] = [bit(ad, i) for _, ad, _ in ops]
        # DIN only matters on writes; hold the last written value on reads to avoid needless toggling
        last, vals = 0, []
        for op, _, d in ops:
            if op == "W": last = d
            vals.append(bit(last, i))
        sig[f"DIN{i}"] = vals

    def dump(name, pts):
        with open(os.path.join(a.out, f"pwl_{name}.txt"), "w") as f:
            for t, v in pts:
                f.write(f"{t:.6e} {v:.4f}\n")

    dump("CLK", clk)
    for k, v in sig.items():
        dump(k, step_wave(v))

    with open(os.path.join(a.out, "expected.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["cycle", "test", "op", "addr", "data_bin", "t_edge", "t_sample"])
        for k, (op, ad, d) in enumerate(ops):
            test = ("i" if k < 32 else ("ii" if k < 64 else "iii")) if a.mode == "verify" else a.mode
            w.writerow([k, test, op, ad, format(d, "04b"), f"{(k+1)*T:.6e}", f"{(k+1)*T + a.frac*T:.6e}"])

    t_stop = (n + 2) * T
    with open(os.path.join(a.out, "README.txt"), "w") as f:
        f.write(f"T = {T:.3e} s, VDD = {V}, {n} cycles, stop time = {t_stop:.3e} s\n")
        f.write("In each vpwl / vsource (type=pwl) set: file = <abs path>/pwl_<NAME>.txt\n")
        f.write("ADDRi / DINi are bit i (bit 0 = LSB). DIN bit i -> column i -> DOUT<i>.\n")
        if win:
            t1, t2 = (win[0] + 1) * T, (win[1] + 1) * T
            f.write(f"Power window ({a.mode}): {t1:.4e} .. {t2:.4e} s\n")
            f.write(f'ADE expression: -average(clip(IT("/V0/PLUS") {t1:.4e} {t2:.4e}))*{V}\n')
    print(f"{a.mode}: {n} cycles, T = {T*1e9:.3f} ns, tran stop = {t_stop*1e9:.2f} ns -> {a.out}/")
    if win:
        t1, t2 = (win[0] + 1) * T, (win[1] + 1) * T
        print(f'power window {t1*1e9:.2f}..{t2*1e9:.2f} ns:  -average(clip(IT("/V0/PLUS") {t1*1e9:.6g}n {t2*1e9:.6g}n))*{V}')

if __name__ == "__main__":
    main()
