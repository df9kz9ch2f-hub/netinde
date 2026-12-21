"""Génère la scène (plaques, tubes, trajectoire, caméra) et la bande-son.

Principe : chaque note de la mélodie = un rebond. On place une plaque à
l'endroit exact où se trouve la balle au moment de la note, orientée pour
renvoyer la balle vers le prochain point. Les notes longues passent par un tube.
"""
import json, math, random, sys, wave
import numpy as np

SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 7
FPS = 30
G = 20.0            # gravité (unités/s²)
R = 0.28            # rayon de la balle
PL = 1.15           # longueur plaque
PT = 0.14           # épaisseur plaque
TUBE_R = 0.45
XMAX = 3.0          # la balle reste dans |x| < XMAX
SR = 44100

# ---------------------------------------------------------------- mélodie
# Grieg, "Dans l'antre du roi de la montagne" (domaine public), en la mineur.
# (note, durée en croches)
A_THEME = [("A3",1),("B3",1),("C4",1),("D4",1),("E4",1),("C4",1),("E4",2),
           ("D#4",1),("B3",1),("D#4",2),("D4",1),("A#3",1),("D4",2),
           ("A3",1),("B3",1),("C4",1),("D4",1),("E4",1),("C4",1),("E4",1),("A4",1),
           ("G4",1),("E4",1),("C4",1),("E4",1),("G4",4)]
E_THEME = [("E4",1),("F#4",1),("G4",1),("A4",1),("B4",1),("G4",1),("B4",2),
           ("A#4",1),("F#4",1),("A#4",2),("A4",1),("F4",1),("A4",2),
           ("E4",1),("F#4",1),("G4",1),("A4",1),("B4",1),("G4",1),("B4",1),("E5",1),
           ("D5",1),("B4",1),("G4",1),("B4",1),("D5",4)]

NOTE_IDX = {"C":0,"C#":1,"D":2,"D#":3,"E":4,"F":5,"F#":6,"G":7,"G#":8,"A":9,"A#":10,"B":11}
def freq(n, shift=0):
    name, octv = n[:-1], int(n[-1])
    midi = 12*(octv+1) + NOTE_IDX[name] + shift
    return 440.0 * 2 ** ((midi-69)/12)

def build_score():
    seq = []
    for cyc in range(4):
        shift = 12 if cyc >= 2 else 0
        for n, d in A_THEME + E_THEME:
            seq.append((n, d, shift, cyc == 3))
    seq.append(("A4", 4, 0, False))   # final
    total = sum(d for _, d, _, _ in seq)
    # accélération : la croche passe de 0.34 s à 0.135 s
    e0, e1 = 0.36, 0.15
    events, t, acc = [], 0.9, 0
    for n, d, sh, dbl in seq:
        f = [freq(n, sh)] + ([freq(n, sh-12)] if dbl else [])
        if n == "A4" and d == 4 and acc + d == total:
            f = [freq("A2"), freq("E3"), freq("A3"), freq("C4"), freq("E4"), freq("A4")]
        events.append({"t": t, "freqs": f, "beats": d})
        for _ in range(d):
            u = acc / total
            t += e0 + (e1 - e0) * (u ** 0.85)
            acc += 1
    return events

# ---------------------------------------------------------------- géométrie
GV = np.array([0.0, -G])
def ballistic(p, v, dt):
    return p + v*dt + 0.5*GV*dt*dt

def seg_point_dist(a, b, p):
    ab = b - a; t = np.clip(np.dot(p-a, ab)/max(np.dot(ab, ab), 1e-9), 0, 1)
    return np.linalg.norm(p - (a + t*ab))

def seg_seg_dist(a, b, c, d):
    return min(seg_point_dist(a,b,c), seg_point_dist(a,b,d),
               seg_point_dist(c,d,a), seg_point_dist(c,d,b))

def plate_seg(p, n):
    c = p - n*(R + PT/2)
    tng = np.array([-n[1], n[0]])
    return c - tng*PL/2, c + tng*PL/2, c

def bezier(P, s):
    s = s[:, None]
    return ((1-s)**3)*P[0] + 3*((1-s)**2)*s*P[1] + 3*(1-s)*s*s*P[2] + s**3*P[3]

class World:
    def __init__(s):
        s.plates = []      # dict(a,b,c,n,t)
        s.path = []        # (t, point) échantillons de trajectoire
        s.tubes = []       # dict(P, t0, t1, pts)

    def clear_path(s, pts, t_from, t_to, ignore_plate=None):
        """pts : points de balle candidats. Vérifie contre plaques et tubes."""
        for i, pl in enumerate(s.plates):
            if i == ignore_plate: continue
            for q in pts:
                if seg_point_dist(pl["a"], pl["b"], q) < R + PT/2 + 0.06:
                    return False
        for tb in s.tubes:
            d = np.min(np.linalg.norm(tb["pts"][:, None, :] - np.array(pts)[None], axis=2))
            if d < R + TUBE_R + 0.08: return False
        return True

    def clear_plate(s, a, b, t_now):
        for pl in s.plates:
            if seg_seg_dist(a, b, pl["a"], pl["b"]) < PT + 0.1: return False
        for (t, q) in s.path:
            if abs(t - t_now) < 0.03: continue
            if seg_point_dist(a, b, q) < R + PT/2 + 0.06: return False
        for tb in s.tubes:
            for q in tb["pts"]:
                if seg_point_dist(a, b, q) < TUBE_R + PT/2 + 0.08: return False
        return True

    def clear_tube(s, pts, t0):
        for pl in s.plates:
            for q in pts[::2]:
                if seg_point_dist(pl["a"], pl["b"], q) < TUBE_R + PT/2 + 0.08: return False
        for (t, q) in s.path:
            if t > t0 - 0.06: continue
            if np.min(np.linalg.norm(pts - q, axis=1)) < TUBE_R + R + 0.05: return False
        for tb in s.tubes:
            d = np.min(np.linalg.norm(tb["pts"][:, None, :] - pts[None], axis=2))
            if d < 2*TUBE_R + 0.15: return False
        return True

def arc_table(P, n=200):
    s = np.linspace(0, 1, n); pts = bezier(P, s)
    L = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    return s, pts, L

def make_tube(A, vA, T, rng):
    """Tube en S depuis A (tangente vA). Retourne (P, vB_vec) ou None."""
    va = np.linalg.norm(vA); da = vA/va
    side = -1 if A[0] > 0 else 1
    if rng.random() < 0.3: side = -side
    ang = math.radians(rng.uniform(-75, -35))
    dB = np.array([side*math.cos(ang), math.sin(ang)])
    dB /= np.linalg.norm(dB)
    shape = np.array([side*rng.uniform(1.0, 2.2), -rng.uniform(1.0, 2.0)])
    vb = va
    for _ in range(12):
        Ltgt = T*(va+vb)/2
        lo, hi = 0.05, 6.0
        for _ in range(30):
            k = (lo+hi)/2
            B = A + shape*k
            P = np.array([A, A + da*k*1.1, B - dB*k*1.1, B])
            L = arc_table(P)[2][-1]
            if L < Ltgt: lo = k
            else: hi = k
        drop = A[1] - B[1]
        vb_new = math.sqrt(max(va*va + 2*G*drop*0.75, 1.0))
        vb_new = min(vb_new, 1.8*va + 2)
        if abs(vb_new - vb) < 1e-3: break
        vb = vb_new
    if abs(B[0]) > XMAX: return None
    return P, dB*vb

def solve(seed):
    rng = random.Random(seed)
    events = build_score()
    W = World()
    # départ : balle lâchée
    t0 = events[0]["t"]
    p = np.array([-0.6, 0.0]); v = np.array([0.9, 0.0])
    t_rel = 0.55
    start = (p.copy(), v.copy(), t0 - t_rel)
    p = ballistic(p, v, t_rel); v = v + GV*t_rel
    for k in range(9):
        tt = t0 - t_rel + t_rel*k/8
        W.path.append((tt, ballistic(start[0], start[1], tt - start[2])))
    segs = [("fly", start[2], t0, start[0], start[1])]

    i = 0
    forced_v_in = None
    while i < len(events):
        t = events[i]["t"]
        last = i == len(events)-1
        vin = v
        gap = (events[i+1]["t"] - t) if not last else 1.6
        use_tube = (not last) and gap > 0.5 and len(W.plates) > 2
        best = None
        tries = 0
        while best is None and tries < 6:
            tries += 1
            relax = 1 + 0.35*(tries-1)
            cands = []
            for _ in range(700):
                if use_tube:
                    fa = 0.10
                    dt = fa
                else:
                    dt = gap
                span = max(1.2, 7.5*dt) * relax
                dx = rng.uniform(-1, 1)*span
                dy = rng.uniform(-1.1, 0.35)*span
                q = p + np.array([dx, dy])
                if abs(q[0]) > XMAX: continue
                vout = (q - p - 0.5*GV*dt*dt)/dt
                sp_in, sp_out = np.linalg.norm(vin), np.linalg.norm(vout)
                if sp_out > max(sp_in*1.02, 5.0)*relax or sp_out < 2.0 or sp_out > 15: continue
                n = vout - vin
                if np.linalg.norm(n) < 1e-6: continue
                n = n/np.linalg.norm(n)
                if n[1] < 0.42/relax: continue
                if np.dot(vin, n) > -0.5: continue
                a, b, c = plate_seg(p, n)
                score = -dy*0.35 + rng.random()*1.2 - abs(q[0])*0.25
                score -= abs(sp_out/max(sp_in,1e-6) - 0.85)*2
                if last:
                    score = -abs(n[0])*5 + rng.random()   # plaque finale ~ horizontale
                cands.append((score, q, vout, n, a, b, c, dt))
            cands.sort(key=lambda x: -x[0])
            for (score, q, vout, n, a, b, c, dt) in cands[:120]:
                if not W.clear_plate(a, b, t): continue
                pts = [ballistic(p, vout, dt*k/10) for k in range(2, 11)]
                if not W.clear_path(pts, t, t+dt): continue
                if use_tube:
                    A, vA = q, vout + GV*dt
                    T = gap - dt - 0.14
                    ok = None
                    for _ in range(25):
                        res = make_tube(A, vA, T, rng)
                        if res is None: continue
                        P, vB = res
                        _, tpts, _ = arc_table(P, 60)
                        if not W.clear_tube(tpts, t): continue
                        fb = gap - dt - T
                        qn = ballistic(P[3], vB, fb)
                        if abs(qn[0]) > XMAX: continue
                        pts2 = [ballistic(P[3], vB, fb*k/6) for k in range(1, 7)]
                        if not W.clear_path(pts2, t, t+gap): continue
                        ok = (P, vB, T, fb, tpts); break
                    if ok is None: continue
                    best = (q, vout, n, a, b, c, dt, ok)
                else:
                    best = (q, vout, n, a, b, c, dt, None)
                break
        if best is None:
            return None, i
        q, vout, n, a, b, c, dt, tube = best
        W.plates.append({"a": a, "b": b, "c": c, "n": n, "t": t})
        if tube is None:
            for k in range(1, 11):
                W.path.append((t+dt*k/10, ballistic(p, vout, dt*k/10)))
            segs.append(("fly", t, t+dt, p.copy(), vout.copy()))
            p, v = q, vout + GV*dt
        else:
            P, vB, T, fb, tpts = tube
            for k in range(1, 6):
                W.path.append((t+dt*k/5, ballistic(p, vout, dt*k/5)))
            segs.append(("fly", t, t+dt, p.copy(), vout.copy()))
            ta = t + dt
            W.tubes.append({"P": P, "t0": ta, "t1": ta+T, "pts": tpts})
            segs.append(("tube", ta, ta+T, P, np.linalg.norm(vout + GV*dt), np.linalg.norm(vB)))
            for k in range(1, 7):
                W.path.append((ta+T+fb*k/6, ballistic(P[3], vB, fb*k/6)))
            segs.append(("fly", ta+T, ta+T+fb, P[3].copy(), vB.copy()))
            p, v = ballistic(P[3], vB, fb), vB + GV*fb
        i += 1
    return (W, segs, events), None

# ---------------------------------------------------------------- échantillonnage
_ARC = {}
def ball_at(segs, t):
    for sg in segs:
        if sg[0] == "fly" and sg[1] <= t <= sg[2] + 1e-9:
            return ballistic(sg[3], sg[4], t - sg[1])
        if sg[0] == "tube" and sg[1] <= t <= sg[2]:
            _, t0, t1, P, va, vb = sg
            T = t1 - t0; u = (t - t0)/T
            key = id(P)
            if key not in _ARC: _ARC[key] = arc_table(P, 400)
            s_tab, pts, L = _ARC[key]
            Lt = L[-1]
            h = (2*u**3-3*u**2+1)*0 + (u**3-2*u**2+u)*va*T + (-2*u**3+3*u**2)*Lt + (u**3-u**2)*vb*T
            h = min(max(h, 0), Lt)
            j = np.searchsorted(L, h)
            j = min(max(j, 1), len(L)-1)
            w = (h - L[j-1])/max(L[j]-L[j-1], 1e-9)
            return pts[j-1]*(1-w) + pts[j]*w
    sg = segs[0]
    if t < sg[1]:
        return sg[3].copy()
    last = segs[-1]
    return ballistic(last[3], last[4], t - last[1])

def main():
    res, fail = None, None
    for s in range(SEED, SEED+60):
        res, fail = solve(s)
        if res: print("seed", s); break
        print("seed", s, "bloqué à l'événement", fail)
    W, segs, events = res
    t_end = events[-1]["t"] + 2.6
    nfr = int(t_end*FPS)
    times = np.arange(nfr)/FPS
    ball = np.array([ball_at(segs, t) for t in times])
    # caméra : moyenne gaussienne de la trajectoire (regarde un peu en avance)
    sig = int(0.45*FPS)
    k = np.exp(-0.5*(np.arange(-3*sig, 3*sig+1)/sig)**2); k /= k.sum()
    pad = np.pad(ball, ((3*sig, 3*sig), (0, 0)), mode="edge")
    cam = np.stack([np.convolve(pad[:, j], k, mode="valid") for j in range(2)], 1)
    # fin : la caméra se fige sur la dernière plaque
    t_last = events[-1]["t"]
    i_last = int(t_last*FPS)
    for f in range(i_last, nfr):
        cam[f] = cam[i_last]
    palette = ["#39ff14", "#ff2e88", "#00e5ff", "#b388ff", "#ffea00", "#ff6d00", "#00ffa3", "#ff4040"]
    rng = random.Random(3)
    scene = {
        "fps": FPS, "frames": nfr, "R": R, "PL": PL, "PT": PT, "TUBE_R": TUBE_R,
        "t_final": t_last,
        "plates": [{"c": pl["c"].round(4).tolist(), "ang": math.atan2(pl["n"][1], pl["n"][0]) - math.pi/2,
                    "t": pl["t"], "color": rng.choice(palette)} for pl in W.plates],
        "tubes": [{"P": tb["P"].round(4).tolist(), "t0": tb["t0"], "t1": tb["t1"],
                   "color": rng.choice(palette)} for tb in W.tubes],
        "ball": ball.round(4).tolist(), "cam": cam.round(4).tolist(),
    }
    json.dump(scene, open("scene.json", "w"))
    print(f"{len(W.plates)} plaques, {len(W.tubes)} tubes, {t_end:.1f}s, {nfr} images")
    # positions x aux impacts pour la stéréo
    xs = [pl["c"][0] for pl in W.plates]
    synth(events, xs, t_end)

# ---------------------------------------------------------------- audio
def piano(f, dur, vel=1.0):
    n = int(dur*SR); t = np.arange(n)/SR
    out = np.zeros(n)
    B = 0.0004
    for h in range(1, 12):
        fh = f*h*math.sqrt(1 + B*h*h)
        if fh > SR/2.2: break
        amp = (1/h**1.2) * (1.0 if h < 3 else 0.7)
        dec = 1.6 + 0.9*h + f/400
        out += amp*np.sin(2*math.pi*fh*t + h*0.7)*np.exp(-dec*t)
    att = np.minimum(t/0.004, 1)
    hammer = np.random.default_rng(int(f)).normal(0, 1, n)*np.exp(-t*90)*0.08
    out = (out*att + hammer)*vel
    return out

def synth(events, xs, t_end):
    n = int((t_end+0.5)*SR)
    L = np.zeros(n); Rr = np.zeros(n)
    for ev, x in zip(events, xs):
        i0 = int(ev["t"]*SR)
        final = len(ev["freqs"]) > 2
        for f in ev["freqs"]:
            s = piano(f, 3.5 if final else 2.0, 0.55 if final else 0.8)
            pan = float(np.clip(x/XMAX, -1, 1))*0.45
            m = min(len(s), n-i0)
            L[i0:i0+m] += s[:m]*(1-pan)*0.5
            Rr[i0:i0+m] += s[:m]*(1+pan)*0.5
        if final:   # impact grave + souffle
            t = np.arange(int(1.5*SR))/SR
            boom = np.sin(2*math.pi*(55*np.exp(-t*2))*t)*np.exp(-t*3)*0.9
            boom += np.random.default_rng(1).normal(0, 1, len(t))*np.exp(-t*6)*0.12
            m = min(len(t), n-i0)
            L[i0:i0+m] += boom[:m]; Rr[i0:i0+m] += boom[:m]
    # réverbération (convolution avec bruit décroissant)
    rng = np.random.default_rng(5)
    tir = np.arange(int(1.8*SR))/SR
    irL = rng.normal(0, 1, len(tir))*np.exp(-tir*3.2)
    irR = rng.normal(0, 1, len(tir))*np.exp(-tir*3.2)
    def conv(x, ir):
        N = 1 << int(math.ceil(math.log2(len(x)+len(ir))))
        return np.fft.irfft(np.fft.rfft(x, N)*np.fft.rfft(ir, N), N)[:len(x)]
    wetL, wetR = conv(L, irL), conv(Rr, irR)
    wetL *= 0.25/np.max(np.abs(wetL)+1e-9)*np.max(np.abs(L)); wetR *= 0.25/np.max(np.abs(wetR)+1e-9)*np.max(np.abs(Rr))
    L, Rr = L + wetL, Rr + wetR
    fade = np.ones(n); fl = int(1.0*SR); fade[-fl:] = np.linspace(1, 0, fl)
    st = np.stack([L*fade, Rr*fade], 1)
    st = np.tanh(st/np.max(np.abs(st))*1.3)*0.85
    pcm = (st*32767).astype(np.int16)
    with wave.open("audio.wav", "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())

if __name__ == "__main__":
    main()
