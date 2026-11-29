#!/usr/bin/env python3
"""Allinea una traccia audio pulita all'audio di un riversamento da nastro
che gira a velocita' leggermente diversa (tipico di Betamax/VHS).

1) cerca la velocita' del nastro rispetto alla traccia pulita;
2) misura lo scarto locale ogni secondo;
3) calcola una corrispondenza a tratti (velocita' diversa per tratto, senza salti);
4) stampa, per ogni tratto, dove metterlo sulla timeline e a che velocita'.

Uso:
  python3 allinea_audio.py --nastro nastro.wav --pulita pulita.wav [--nodi 4.2 50 62 118 163.3]
  python3 allinea_audio.py --nastro nastro.wav --verifica mix.wav --spostamento 3.2

I WAV si preparano con afconvert (macOS), ad esempio:
  afconvert -f WAVE -d LEI16@8000 -c 1 video.mp4 nastro.wav
Richiede numpy.
"""
import argparse, wave
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

FR = 100  # valori di inviluppo al secondo (10 ms)


def load(path):
    w = wave.open(path)
    sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
    x = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768
    if ch > 1:
        x = x.reshape(-1, ch).mean(1)
    hop = sr // FR
    m = len(x) // hop
    return np.log1p((x[:m * hop].reshape(m, hop) ** 2).mean(1) * 1e4)  # inviluppo logaritmico


def z(a):
    a = a - a.mean(); s = a.std()
    return a / s if s > 0 else a


def ncc_all(q, c):
    w = sliding_window_view(c, len(q))
    return ((w - w.mean(1, keepdims=True)) / (w.std(1, keepdims=True) + 1e-9)) @ q / len(q)


def stretched(c, speed):
    t = np.arange(0, len(c) - 1, speed)
    return np.interp(t, np.arange(len(c)), c)


def coarse(T, C, t0, dur, speeds):
    q = z(T[int(t0 * FR):int((t0 + dur) * FR)])
    best = (-9, 1.0, 0.0)
    for sp in speeds:
        nc = ncc_all(q, stretched(C, sp))
        k = int(nc.argmax())
        if nc[k] > best[0]:
            best = (float(nc[k]), float(sp), k * sp / FR)
    return best  # ncc, velocita', posizione nella traccia pulita


def local(T, C, t0, pred, speed, win=3.0, rad=0.4):
    n = int(win * FR); q = z(T[int(round(t0 * FR)):int(round(t0 * FR)) + n])
    if len(q) < n:
        return -9, 0
    best = (-9, 0.0)
    for d in np.arange(-rad, rad + 1e-9, 0.005):
        tt = (pred + d + np.arange(n) / FR * speed) * FR
        if tt[0] < 0 or tt[-1] >= len(C) - 1:
            continue
        v = float(q @ z(np.interp(tt, np.arange(len(C)), C)) / n)
        if v > best[0]:
            best = (v, d)
    return best


def allinea(a):
    T, C = load(a.nastro), load(a.pulita)
    lenT, lenC = len(T) / FR, len(C) / FR
    # prova piu' finestre da 20 s (una puo' cadere su uno stacco) e tiene la migliore
    cands = []
    for frac in (0.2, 0.35, 0.5, 0.65, 0.8):
        t0 = max(0.0, lenT * frac - 10)
        pk, sp, pos = coarse(T, C, t0, 20, np.arange(0.90, 1.1001, 0.0025))
        cands.append((pk, sp, pos, t0))
    good = [c for c in cands if c[0] > 0.5]
    if len(good) >= 2:  # retta tra le finestre affidabili: velocita' media su tutto il nastro
        sp, off = np.polyfit([c[3] for c in good], [c[2] for c in good], 1)
        pk = float(np.mean([c[0] for c in good]))
    else:
        pk, sp, pos, t0 = max(cands)
        off = pos - sp * t0
    print(f"velocita' stimata {sp:.4f} (ncc {pk:.2f}); pulita = {sp:.4f} * nastro {off:+.3f} s")
    if pk < 0.5:
        print("ATTENZIONE: corrispondenza debole, le tracce potrebbero non essere la stessa registrazione")
    pts = []
    for t0 in np.arange(1.0, lenT - 4, 1.0):
        pred = sp * t0 + off
        if pred < 0 or pred > lenC - 4:
            continue
        v, d = local(T, C, t0, pred, sp)
        if v > 0.6:
            pts.append((t0, pred + d))
    pts = np.array(pts)
    print(f"punti affidabili: {len(pts)}")
    start, end = -off / sp, (lenC - off) / sp
    knots = np.array(a.nodi) if a.nodi else np.linspace(start, end, max(2, int((end - start) // a.passo) + 2))
    A = np.zeros((len(pts), len(knots)))
    for i, t in enumerate(pts[:, 0]):
        k = min(max(np.searchsorted(knots, t) - 1, 0), len(knots) - 2)
        u = (t - knots[k]) / (knots[k + 1] - knots[k]); A[i, k] = 1 - u; A[i, k + 1] = u
    y, *_ = np.linalg.lstsq(A, pts[:, 1], rcond=None)
    res = np.abs(A @ y - pts[:, 1]) * 1000
    print(f"errore residuo: mediana {np.median(res):.0f} ms, 95% {np.percentile(res, 95):.0f} ms")
    print("\ntratto  nastro da  nastro a  pulita da  velocita'")
    for i in range(len(knots) - 1):
        slope = (y[i + 1] - y[i]) / (knots[i + 1] - knots[i])
        a0, s0 = knots[i], y[i]
        if s0 < 0:  # il tratto parte prima dell'inizio della traccia pulita
            a0, s0 = a0 - s0 / slope, 0.0
        print(f"{i + 1:5d}  {a0:9.3f}  {knots[i + 1]:8.3f}  {s0:9.4f}  {slope * 100:8.4f}%")
    print("\nSulla timeline: posizione = nastro da - secondi tagliati all'inizio;"
          " durata sorgente = (nastro a - nastro da) * velocita'.")


def verifica(a):
    T, M = load(a.nastro), load(a.verifica)
    offs = []
    for tl in np.arange(2, len(M) / FR - 5, 2.0):
        n = 300; i = int(round((tl + a.spostamento) * FR)); q = z(T[i:i + n])
        if len(q) < n:
            continue
        best = (-9, 0)
        for d in range(-30, 31):
            j = int(round(tl * FR)) + d
            if 0 <= j and j + n <= len(M):
                v = float(q @ z(M[j:j + n]) / n)
                if v > best[0]:
                    best = (v, d * 10)
        if best[0] > 0.6:
            offs.append(best[1])
    offs = np.array(offs)
    print(f"finestre affidabili {len(offs)}; scarto mediano {np.median(offs):+.0f} ms,"
          f" 95% entro {np.percentile(np.abs(offs), 95):.0f} ms")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--nastro", required=True, help="WAV dell'audio del riversamento")
    ap.add_argument("--pulita", help="WAV della traccia pulita")
    ap.add_argument("--nodi", type=float, nargs="*", help="secondi del nastro dove cambiare velocita'")
    ap.add_argument("--passo", type=float, default=45.0, help="distanza tra i nodi automatici (s)")
    ap.add_argument("--verifica", help="WAV del mix esportato da FilmCraft")
    ap.add_argument("--spostamento", type=float, default=0.0, help="secondi tagliati all'inizio della sequenza")
    a = ap.parse_args()
    verifica(a) if a.verifica else allinea(a)
