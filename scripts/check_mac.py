#!/usr/bin/env python3
"""
Pass/fail checker for Part 3 (3.5). Reads a ViVA CSV export containing /ACC<0>../ACC<11> and /DONE
(optionally /CLK) and the expected.csv written by gen_mac_stim.py.

For each test: finds the first rising edge of DONE after the START edge, reports the number of
cycles from START to DONE, samples ACC half a period after DONE rises and again just before the
end of the test window (to check that ACC holds), and compares with the expected value.

If the CSV also contains the MAC supply current (column name containing V13, e.g. "/V13/PLUS"),
E_dot = VDD * |integral of I| from the START edge to DONE is reported as well.

Usage:
  python3 check_mac.py mac.csv stim_mac/expected.csv --T 2n [--vdd 0.8] [--supply V13]
"""
import sys, csv, re, argparse, bisect, os

def parse_time(s):
    s = s.strip().lower(); mult = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6}
    return float(s[:-1]) * mult[s[-1]] if s[-1] in mult else float(s)

def load(path):
    rows = list(csv.reader(open(path)))
    hdr = rows[0]; waves = {}
    for j in range(0, len(hdr), 2):
        name = hdr[j].rsplit(" ", 1)[0].strip().replace("\\", "")
        xs, ys = [], []
        for r in rows[1:]:
            if j + 1 < len(r) and r[j] and r[j + 1]:
                xs.append(float(r[j])); ys.append(float(r[j + 1]))
        waves[name] = (xs, ys)
    return waves

def sample(w, t):
    xs, ys = w; i = bisect.bisect_left(xs, t)
    if i <= 0: return ys[0]
    if i >= len(xs): return ys[-1]
    x0, x1, y0, y1 = xs[i-1], xs[i], ys[i-1], ys[i]
    return y0 + (y1 - y0) * (t - x0) / (x1 - x0) if x1 > x0 else y1

def first_rise(w, th, t0, t1):
    xs, ys = w
    for i in range(1, len(xs)):
        if xs[i] <= t0: continue
        if xs[i] > t1: break
        if ys[i-1] < th <= ys[i]:
            return xs[i-1] + (th - ys[i-1]) * (xs[i] - xs[i-1]) / (ys[i] - ys[i-1])
    return None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wave_csv"); ap.add_argument("expected_csv")
    ap.add_argument("--T", required=True); ap.add_argument("--vdd", type=float, default=0.8)
    ap.add_argument("--supply", default="V13", help="name fragment of the MAC supply current column, e.g. V13")
    a = ap.parse_args()
    T, th = parse_time(a.T), a.vdd / 2
    W = load(a.wave_csv)
    acc = {}
    for k in W:
        m = re.search(r"ACC<(\d+)>", k)
        if m: acc[int(m.group(1))] = W[k]
    done = next((W[k] for k in W if re.search(r"(^|/)DONE$", k)), None)
    if len(acc) != 12 or done is None:
        sys.exit(f"need /ACC<0>../ACC<11> and /DONE in the CSV; found ACC bits {sorted(acc)}, DONE={'yes' if done else 'no'}")
    isup = next((W[k] for k in W if a.supply in k and ("PLUS" in k or ":p" in k or "/I" in k or k.startswith("I"))), None)
    def energy(t0, t1):
        xs, ys = isup; e = 0.0
        for i in range(1, len(xs)):
            if xs[i] <= t0 or xs[i-1] >= t1: continue
            x0, x1 = max(xs[i-1], t0), min(xs[i], t1)
            y0, y1 = sample(isup, x0), sample(isup, x1)
            e += 0.5 * (y0 + y1) * (x1 - x0)
        return abs(e) * a.vdd
    word = lambda t: sum((1 if sample(acc[b], t) > th else 0) << b for b in range(12))
    out = []
    print(f"{'test':>4} {'expected':>9} {'at DONE':>8} {'at end':>7} {'cycles':>6} {'t_START':>9} {'t_DONE':>9} {'E_dot':>9}  result")
    for r in csv.DictReader(open(a.expected_csv)):
        ts, te, e = float(r["t_start_edge"]), float(r["t_window_end"]), int(r["acc"])
        td = first_rise(done, th, ts, te)
        if td is None:
            print(f"{r['test']:>4} {e:>9} {'-':>8} {'-':>7} {'-':>6}  FAIL (DONE never rose)")
            out.append([r["test"], e, "", "", "", "FAIL"]); continue
        cycles = int((td - ts) // T) + 1   # DONE rises after the clock edge that sets it
        v1, v2 = word(td + T / 2), word(te - 0.2 * T)
        ok = v1 == e and v2 == e and cycles <= 20
        en = f"{energy(ts, td)*1e12:.3f}pJ" if isup else "-"
        print(f"{r['test']:>4} {e:>9} {v1:>8} {v2:>7} {cycles:>6} {ts*1e9:>8.2f}n {td*1e9:>8.2f}n {en:>9}  {'PASS' if ok else 'FAIL'}")
        out.append([r["test"], e, v1, v2, cycles, f"{ts:.4e}", f"{td:.4e}", en, "PASS" if ok else "FAIL"])
    p = os.path.join(os.path.dirname(os.path.abspath(a.wave_csv)), "mac_passfail.csv")
    with open(p, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["test", "expected", "acc_at_done", "acc_at_end", "cycles_start_to_done", "t_start", "t_done", "E_dot", "result"]); w.writerows(out)
    print(f"\nwrote {p}")

if __name__ == "__main__":
    main()
