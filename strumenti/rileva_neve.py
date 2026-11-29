#!/usr/bin/env python3
"""Misura fotogramma per fotogramma neve, schermo vuoto e salti d'immagine
in una sequenza FilmCraft aperta, tramite il server di controllo.

Uso:
  python3 rileva_neve.py --da 420 --a 480 [--da 1120 --a 1150 ...] [--fps 25] [--porta 9876] [--elemento ID]

Richiede: FilmCraft avviato con --control e FILMCRAFT_CONTROL_TOKEN
(oppure il token in ~/.kiro/filmcraft_token), Pillow e numpy.
Le colonne stampate:
  hg    dettaglio orizzontale medio: piu' del doppio della mediana della zona = NEVE,
        quasi 0 = schermo pieno
  luma  luminosita' media (0-255): bassa e piatta = nero/blu di pausa
  diff  differenza media dal fotogramma precedente: alta (> ~40) = salto o strappo
"""
import argparse, json, os, socket, tempfile
import numpy as np
from PIL import Image

TICKS_PER_SECOND = 254016000000


def token():
    return os.environ.get("FILMCRAFT_CONTROL_TOKEN") or open(os.path.expanduser("~/.kiro/filmcraft_token")).read().strip()


def rpc(port, method, params):
    with socket.create_connection(("127.0.0.1", port), timeout=120) as s:
        s.sendall((json.dumps({"id": 1, "token": token(), "method": method, "params": params}) + "\n").encode())
        return json.loads(s.makefile("r", encoding="utf-8").readline())


def export_frame(port, frame, fps, path, item=None):
    params = {"path": path, "format": "png", "time": frame * TICKS_PER_SECOND // fps}
    # senza --elemento legge la sequenza attiva; con --elemento legge il file sorgente
    params.update({"target": "source", "item": item} if item is not None else {"target": "program"})
    r = rpc(port, "engine.execute", {"command": "file.exportFrame", "params": params})
    if not r.get("ok"):
        raise RuntimeError(r.get("error"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--da", type=int, action="append", required=True, help="primo fotogramma della zona")
    ap.add_argument("--a", type=int, action="append", required=True, help="ultimo fotogramma della zona")
    ap.add_argument("--fps", type=int, default=25)
    ap.add_argument("--elemento", type=int, help="id del media nel progetto (project.inspect) da analizzare al posto della sequenza")
    ap.add_argument("--porta", type=int, default=int(os.environ.get("FILMCRAFT_CONTROL_PORT", "9876")))
    ap.add_argument("--cartella", default=tempfile.mkdtemp(prefix="fotogrammi_"))
    a = ap.parse_args()
    os.makedirs(a.cartella, exist_ok=True)
    print(f"fotogrammi in {a.cartella}")
    for start, end in zip(a.da, a.a):
        print(f"--- zona {start}-{end}")
        rows, prev = [], None
        for f in range(start, end + 1):
            p = os.path.join(a.cartella, f"f{f:06d}.png")
            if not os.path.exists(p):
                export_frame(a.porta, f, a.fps, p, a.elemento)
            y = np.asarray(Image.open(p).convert("L"), dtype=np.float32)
            hg = float(np.abs(np.diff(y, axis=1)).mean())
            diff = float(np.abs(y - prev).mean()) if prev is not None else float("nan")
            rows.append((f, hg, float(y.mean()), diff))
            prev = y
        base = float(np.median([r[1] for r in rows]))  # dettaglio tipico della zona
        for f, hg, luma, diff in rows:
            flag = []
            if hg > 2 * base: flag.append("NEVE")
            if hg < 0.5 and luma < 40: flag.append("VUOTO")
            if diff > 40: flag.append("SALTO")
            print(f"{f:6d}  {f / a.fps:8.2f}s  hg {hg:5.2f}  luma {luma:6.1f}  diff {diff:6.2f}  {' '.join(flag)}")

if __name__ == "__main__":
    main()
