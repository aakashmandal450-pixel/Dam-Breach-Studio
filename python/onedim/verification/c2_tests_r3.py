"""C2 verification, revision 3 (follow-up agreed 2026-11-29) - separating the C2 effect from the CFL effect.

V5bs  physical disturbances with a same-CFL control: C2 and the explicit scheme at the same stable CFL
      (free surface 0.45, conduit 0.186), plus C2 at CFL 0.9. Oscillation envelope of the two junction
      cells in 5 s windows after the disturbance reaches the junction, each normalised by the run's own
      first window; every window is reported. Pass (same-CFL control): C2 / explicit <= 1.25 in every window
      where the explicit envelope is above 1 % of its first window. C2 at 0.9 against explicit at the
      same-CFL value is reported, not gated (it mixes the CFL effect). End states: both runs continue up to
      600 s more; compared to 1e-6 only if both are steady (residual < 1e-10), else INCONCLUSIVE.
V7bs  closed free-surface reach: explicit and C2 at CFL 0.8 added to revision 2's 0.1 / 0.45 / 0.9 runs.
      Question: is the 10 s window-mean energy rise of C2 at 0.9 (2.8e-6) a C2 effect or a CFL effect?
COSTs breach open 2 -> 40 m: explicit at 0.9, 0.5 and 0.25 x its predicted critical CFL and C2 at 0.9 and
      0.45, all against the finest explicit run (0.25 x): which run produced the 11 mm difference?

Uses the cached steady states of revision 2 (computed if missing).
Usage: python -B -u -m onedim.verification.c2_tests_r3 [--workers N] [--only V5bs,V7bs,COSTs]
"""
from __future__ import annotations

import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np

from .c2_tests_r2 import GEOMS, build, converge, make_steady, _cache_file, _set, v7br
from .c2_tests import dt_unit
from .b12d_theory_check import predict

SAME = {"ff 0.0667 -> 1 m": 0.45, "pf 0.2 conduit -> 1 m": 0.186}


# ------------------------------------------------------------------------------------------ V5bs
def v5bs(name, dist, coupling, cfl, t_more=600.0):
    m, n, q = build(name)
    x0, _, _ = converge(m, name)
    d1 = dt_unit(m)
    mm, _, _ = build(name, coupling=coupling)
    _set(mm, x0); mm.cfl = 1e3
    if dist == "inflow +10 %":
        mm.bc_left = dict(mm.bc_left); mm.bc_left["Q"] = 1.1 * q
    elif dist == "tailwater +5 cm":
        mm.bc_right = dict(mm.bc_right); mm.bc_right["eta"] += 0.05
    else:
        hn = mm.depth()[n - 1]; Tn = float(mm.C.width_h(np.array([hn]), rows=[n - 1])[0])
        mm.A[n - 1] += Tn * 0.02
    V0 = mm.water_volume(); mm.vol_in = mm.vol_out = 0.0
    dt = cfl * d1
    T = 100.0 if name.startswith("ff") else 60.0
    tt, st = [], []
    next_s = 0.0
    while mm.t < T - 1e-12:
        mm.step(min(dt, T - mm.t))
        if mm.t >= next_s - 1e-12:
            tt.append(mm.t); st.append(mm.stage()[[n - 1, n]].copy()); next_s += 0.05
    w_err = mm.water_error(V0)
    mm.cfl = cfl
    steady = mm.run_to_steady(tol=1e-10, check_every=500, t_max=mm.t + t_more)
    return dict(test="V5bs", case=name, dist=dist, coupling=coupling, cfl=cfl, t=tt, st=[s.tolist() for s in st],
                A_end=mm.A.tolist(), Q_end=mm.Q.tolist(), steady=bool(steady), resid=mm.steady_residual,
                water_err=w_err, c2_fallback=mm.c2_fallback, c2_skipped=mm.c2_skipped_ad)


def _windows(t, st, start, T, width=5.0):
    t = np.array(t); st = np.array(st)
    env = []
    for a in np.arange(start, T - width + 1e-9, width):
        w = (t >= a) & (t < a + width)
        env.append(float(np.max(np.ptp(st[w], axis=0))) if w.sum() > 1 else float("nan"))
    return np.array(env)


# ------------------------------------------------------------------------------------------ COSTs
def costs(name, coupling, factor):
    m, n, q = build(name)
    x0, _, _ = converge(m, name)
    d1 = dt_unit(m)
    pr = predict(m, n, +1)
    crit = pr["dt_pred"] / d1
    cfl = factor if coupling == "c2" else factor * min(crit, 1.0)
    mm, _, _ = build(name, coupling=coupling)
    _set(mm, x0); mm.cfl = 1e3
    hn = mm.depth()[n - 1]; Tn = float(mm.C.width_h(np.array([hn]), rows=[n - 1])[0])
    mm.A[n - 1] += Tn * 0.02
    t0 = time.perf_counter(); steps = 0
    ts, sj = [], []
    while mm.t < 20.0 - 1e-12:
        mm.step(min(cfl * d1, 20.0 - mm.t)); steps += 1
        if steps % 10 == 0:
            ts.append(mm.t); sj.append(float(mm.stage()[n]))
    wall = time.perf_counter() - t0
    sj = np.array(sj); ts = np.array(ts)
    late = ts > 15.0
    return dict(test="COSTs", case=name, coupling=coupling, factor=factor, cfl=cfl, crit_pred=crit, steps=steps,
                wall=wall, eta=mm.stage().tolist(), osc_late=float(np.ptp(sj[late])) if late.any() else float("nan"),
                finite=bool(np.all(np.isfinite(mm.A))))


# ------------------------------------------------------------------------------------------ driver
def jobs(only):
    J = []
    if "V5bs" in only:
        for name, same in SAME.items():
            for dist in ("inflow +10 %", "tailwater +5 cm", "2 cm bump"):
                for coup, c in (("c2", 0.9), ("c2", same), ("none", same)):
                    J.append((f"V5bs {name} {dist} {coup} {c}", v5bs, (name, dist, coup, c)))
    if "V7bs" in only:
        for sch, c in (("explicit", 0.8), ("c2", 0.8), ("explicit", 0.45), ("c2", 0.45), ("c2", 0.9)):
            J.append((f"V7bs ff {sch} {c}", v7br, ("ff", sch, c)))
    if "COSTs" in only:
        name = "breach: open 2 m -> 40 m, h 2 m"
        for coup, f in (("none", 0.9), ("none", 0.5), ("none", 0.25), ("c2", 0.9), ("c2", 0.45)):
            J.append((f"COSTs {name} {coup} {f}", costs, (name, coup, f)))
    return J


def report(res):
    tally = {"PASS": 0, "FAIL": 0, "INCONCLUSIVE": 0}

    def mark(v):
        tally[v] += 1
        return v

    print("\n--- V5bs physical disturbances with a same-CFL control ---")
    grp = {}
    for r in [r for r in res if r["test"] == "V5bs"]:
        grp.setdefault((r["case"], r["dist"]), {})[(r["coupling"], r["cfl"])] = r
    for (case, dist), d in sorted(grp.items()):
        same = SAME[case]
        e, c, c9 = d.get(("none", same)), d.get(("c2", same)), d.get(("c2", 0.9))
        if not (e and c and c9):
            print(f"      {case} {dist}: incomplete"); continue
        T = 100.0 if case.startswith("ff") else 60.0
        te, se = np.array(e["t"]), np.array(e["st"])
        dev = np.max(np.abs(se - se[-1]), axis=1)
        arrive = float(te[np.argmax(dev > 0.1 * dev.max())]) if dev.max() > 0 else float(te[0])
        Ee = _windows(e["t"], e["st"], arrive, T); Ec = _windows(c["t"], c["st"], arrive, T)
        E9 = _windows(c9["t"], c9["st"], arrive, T)
        ne, nc, n9 = Ee / Ee[0], Ec / Ec[0], E9 / E9[0]
        valid = ne > 0.01
        rat = Ec[valid] / Ee[valid]
        rat9 = E9[valid] / Ee[valid]
        env_ok = bool(np.all(rat <= 1.25)) if rat.size else True
        if c["steady"] and e["steady"]:
            A1, A2 = np.array(c["A_end"]), np.array(e["A_end"]); Q1, Q2 = np.array(c["Q_end"]), np.array(e["Q_end"])
            dA = float(np.max(np.abs(A1 - A2)) / np.max(np.abs(A2))); dQ = float(np.max(np.abs(Q1 - Q2)) / np.max(np.abs(Q2)))
            end = f"end states (both steady) dA {dA:.1e}, dQ {dQ:.1e}"
            v = "PASS" if (env_ok and dA < 1e-6 and dQ < 1e-6 and abs(c["water_err"]) < 1e-10) else "FAIL"
        else:
            end = (f"end state INCONCLUSIVE (steady: C2 {c['steady']}, explicit {e['steady']}; residuals A/Q "
                   f"C2 {c['resid'][0]:.0e}/{c['resid'][1]:.0e}, explicit {e['resid'][0]:.0e}/{e['resid'][1]:.0e})")
            v = "INCONCLUSIVE" if env_ok else "FAIL"
        print(f"{mark(v):12s} {case:22s} {dist:16s} arrival {arrive:5.1f} s; same CFL {same}: C2/explicit envelope max "
              f"{(rat.max() if rat.size else float('nan')):.3f} over {rat.size} windows (<= 1.25); {end}")
        print(f"             first-window envelope: explicit {Ee[0]:.2e} m, C2 (same CFL) {Ec[0]:.2e} m, C2 (CFL 0.9) {E9[0]:.2e} m")
        print("             normalised envelopes, window by window (5 s):")
        print("               explicit " + " ".join(f"{x:.3f}" for x in ne))
        print("               C2 same  " + " ".join(f"{x:.3f}" for x in nc))
        print("               C2 0.9   " + " ".join(f"{x:.3f}" for x in n9))
        print("               ratio C2 same / explicit " + " ".join(f"{x:.2f}" for x in (Ec / Ee)))
        print("               ratio C2 0.9  / explicit " + " ".join(f"{x:.2f}" for x in (E9 / Ee)) + "   (reported, not gated)")
        print(f"             water err C2 {c['water_err']:.1e}; C2 fallback {c['c2_fallback']}, skipped {c['c2_skipped']}")

    print("\n--- V7bs closed free-surface reach (100 s): C2 effect or CFL effect? ---")
    v7 = {(r["scheme"], r["cfl"]): r for r in res if r["test"] == "V7br"}
    for key in sorted(v7):
        r = v7[key]
        print(f"      {key[0]:8s} CFL {key[1]:<5}: dissipated {100 * r['dissipated']:+.4f} %, worst single step {r['worst_step']:.1e}, "
              f"max cumulative drift {r['drift_max']:+.1e}, largest 10 s window-mean rise {r['window_up']:.1e}, "
              f"slope (2nd half) {r['slope']:+.1e} /s, C2 blocks {r['c2_blocks']}")
    e8, c8, c9 = v7.get(("explicit", 0.8)), v7.get(("c2", 0.8)), v7.get(("c2", 0.9))
    if e8 and c8:
        stable = abs(e8["drift_max"]) < 1e-3
        ratio = c8["dissipated"] / e8["dissipated"] if e8["dissipated"] > 0 else float("nan")
        same = 0.8 <= ratio <= 1.25 and c8["worst_step"] <= 10 * max(e8["worst_step"], 1e-16) and \
            c8["window_up"] <= 10 * max(e8["window_up"], 1e-12)
        v = "PASS" if (stable and same) else ("INCONCLUSIVE" if not stable else "FAIL")
        print(f"{mark(v):12s} CFL 0.8 control (explicit {'stable' if stable else 'NOT stable'}): dissipation C2/explicit {ratio:.3f}; "
              f"worst step C2 {c8['worst_step']:.1e} vs explicit {e8['worst_step']:.1e}; window-mean rise C2 {c8['window_up']:.1e} vs "
              f"explicit {e8['window_up']:.1e} (C2 within 10 x of explicit)")
        if c9:
            print(f"             C2 at 0.9: window-mean rise {c9['window_up']:.1e}, max cumulative drift {c9['drift_max']:+.1e}")

    print("\n--- COSTs breach open 2 m -> 40 m: which run gives the 11 mm difference? ---")
    cs = {(r["coupling"], r["factor"]): r for r in res if r["test"] == "COSTs"}
    ref = cs.get(("none", 0.25))
    if ref:
        Er = np.array(ref["eta"])
        for key in (("none", 0.9), ("none", 0.5), ("none", 0.25), ("c2", 0.9), ("c2", 0.45)):
            if key in cs:
                r = cs[key]
                de = float(np.max(np.abs(np.array(r["eta"]) - Er)))
                lab = f"explicit {key[1]} x critical" if key[0] == "none" else f"C2 CFL {key[1]}"
                print(f"      {lab:24s} CFL {r['cfl']:.4f}: {r['steps']:7d} steps, {r['wall']:7.1f} s; max stage difference from "
                      f"explicit 0.25 x critical {1e3 * de:8.3f} mm; late oscillation at the junction {1e3 * r['osc_late']:.3f} mm")
        print(f"      (predicted critical CFL {ref['crit_pred']:.4f})")
    print(f"\nRESULT revision 3: {tally['PASS']} pass, {tally['FAIL']} fail, {tally['INCONCLUSIVE']} inconclusive")


def main():
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else (os.cpu_count() or 1)
    only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else ["V5bs", "V7bs", "COSTs"]
    J = jobs(only)
    T0 = time.time()
    need = [g for g in GEOMS if any(g in lab for lab, _, _ in J) and not os.path.exists(_cache_file(g))]
    print(f"C2 verification revision 3 ({', '.join(only)}): {len(J)} jobs on {workers} workers; "
          f"{len(need)} steady states to compute (the others are cached)", flush=True)
    if need:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for r in ex.map(make_steady, need):
                print(f"[{time.time() - T0:6.0f} s] steady: {r['name']}: converged {r['ok']} at t = {r['t']:.0f} s", flush=True)
    res = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(fn, *args): lab for lab, fn, args in J}
        for f in as_completed(futs):
            lab = futs[f]
            try:
                res.append(f.result())
                print(f"[{time.time() - T0:6.0f} s] done: {lab}", flush=True)
            except Exception as e:
                import traceback
                traceback.print_exc()
                print(f"[{time.time() - T0:6.0f} s] ERROR {lab}: {e!r}", flush=True)
    print("\n================ RESULTS ================")
    report(res)
    print(f"({time.time() - T0:.0f} s)")


if __name__ == "__main__":
    main()
