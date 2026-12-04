# Guida FilmCraft + Kiro

Guida per montare video con [FilmCraft](https://github.com/storytold/filmcraft) pilotato da Kiro tramite MCP, con un esempio completo di trailer in stile Apple iMovie.

- **Guida interattiva:** <https://sbonanno.github.io/guida-filmcraft-kiro/> (file `index.html`)
- **Testato con:** FilmCraft 0.21.0 (e 0.20.1) su macOS, Kiro IDE, Python 3
- **Restauro di riversamenti Betamax/VHS:** [docs/restauro-betamax.md](docs/restauro-betamax.md), con gli script in [`strumenti/`](strumenti/). Metodo completo, strumenti e test nel repository [restauro-videocassette](https://github.com/sbonanno/restauro-videocassette)

Questo README raccoglie la procedura che ha funzionato davvero, insieme ai problemi incontrati e alle loro soluzioni.

## Come funziona

```
Kiro (MCP stdio) → filmcraft_mcp_bridge.py → TCP 127.0.0.1:<porta> → FilmCraft.app
```

Il bridge è uno script Python che risponde a Kiro sul protocollo MCP. Traduce ogni tool (`command_batch`, `render_frame`…) nel metodo JSON-lines del server di controllo di FilmCraft. Non serve il binario `filmcraft-cli`.

## 1. Token di controllo (obbligatorio)

Da FilmCraft 0.20 il server di controllo resta spento senza la variabile `FILMCRAFT_CONTROL_TOKEN`. La variabile deve contenere 64 caratteri esadecimali casuali. Senza token la barra di stato mostra:

> Il server di controllo è disattivato: FILMCRAFT_CONTROL_TOKEN deve contenere 64 caratteri esadecimali casuali

Genera il token una volta, in un file leggibile solo dal tuo utente:

```sh
umask 077
openssl rand -hex 32 > ~/.kiro/filmcraft_token
```

Non mettere il token in `mcp.json`, nei log, negli argomenti della riga di comando o nei repository.

## 2. Avvio di FilmCraft

```sh
FILMCRAFT_CONTROL_TOKEN=$(cat ~/.kiro/filmcraft_token) \
  /Applications/FilmCraft.app/Contents/MacOS/FilmCraft --control 9886 \
  ~/percorso/progetto.fcproj &
```

Il percorso del progetto è facoltativo. Verifica che FilmCraft sia in ascolto:

```sh
lsof -nP -iTCP:9886 -sTCP:LISTEN
```

**Quale porta usare.** La documentazione di FilmCraft usa la 9886 come esempio. Evita la 9876, perché è la porta predefinita dei componenti aggiuntivi MCP di Blender. Qualunque porta scegli, deve essere la stessa qui e nel bridge (variabile `FILMCRAFT_CONTROL_PORT`).

## 3. Il bridge MCP

Salva lo script come `~/.kiro/filmcraft_mcp_bridge.py`. Legge il token da `FILMCRAFT_CONTROL_TOKEN` oppure da `~/.kiro/filmcraft_token`.

<details>
<summary>filmcraft_mcp_bridge.py</summary>

```python
import sys, json, socket, os

# Minimal MCP stdio -> FilmCraft control-server bridge.
# Protocol: docs/control-protocol.md (storytold/filmcraft). Every request carries the token.
PORT = int(os.environ.get("FILMCRAFT_CONTROL_PORT", "9886"))
TOKEN = os.environ.get("FILMCRAFT_CONTROL_TOKEN") or open(os.path.expanduser("~/.kiro/filmcraft_token")).read().strip()
TICKS_PER_SECOND = 254016000000

TOOLS = [
  {"name":"command_list","description":"Elenca i comandi FilmCraft (opzionale filter su id/label)","inputSchema":{"type":"object","properties":{"filter":{"type":"string"}}}},
  {"name":"command_run","description":"Esegue un comando {id, params}","inputSchema":{"type":"object","properties":{"id":{"type":"string"},"params":{"type":"object"}},"required":["id"]}},
  {"name":"command_batch","description":"Esegue in sequenza steps: [{id, params}]","inputSchema":{"type":"object","properties":{"steps":{"type":"array"},"stop_on_error":{"type":"boolean"}},"required":["steps"]}},
  {"name":"doc_inspect","description":"Ispeziona intero progetto e sequenza","inputSchema":{"type":"object","properties":{}}},
  {"name":"project_inspect","description":"Legge bin e media importati","inputSchema":{"type":"object","properties":{}}},
  {"name":"sequence_inspect","description":"Legge tracce, clip in tick ed effetti","inputSchema":{"type":"object","properties":{}}},
  {"name":"media_import","description":"Importa percorsi file nel progetto","inputSchema":{"type":"object","properties":{"paths":{"type":"array","items":{"type":"string"}}},"required":["paths"]}},
  {"name":"render_frame","description":"Salva PNG al timestamp seconds","inputSchema":{"type":"object","properties":{"seconds":{"type":"number"},"path":{"type":"string"}},"required":["seconds","path"]}},
  {"name":"ui_inspect","description":"Stato interfaccia GUI","inputSchema":{"type":"object","properties":{}}},
  {"name":"ui_screenshot","description":"Screenshot finestra o pannello","inputSchema":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}}
]

def rpc(method, params=None):
    with socket.create_connection(("127.0.0.1", PORT), timeout=120) as s:
        req = json.dumps({"id": 1, "token": TOKEN, "method": method, "params": params or {}}) + "\n"
        s.sendall(req.encode())
        return json.loads(s.makefile("r", encoding="utf-8").readline())

def run(cmd, params=None):
    return rpc("engine.execute", {"command": cmd, "params": params or {}})

def handle(name, a):
    if name == "command_list":
        r = rpc("engine.commands")
        f = (a.get("filter") or "").lower()
        if f and isinstance(r.get("result"), list):
            r["result"] = [c for c in r["result"] if f in c.get("id", "").lower() or f in str(c.get("label", "")).lower()]
        return r
    if name == "command_run":
        return run(a["id"], a.get("params"))
    if name == "command_batch":
        out = []
        for i, st in enumerate(a.get("steps", [])):
            r = run(st["id"], st.get("params"))
            out.append({"step": i, "id": st["id"], **r})
            if not r.get("ok") and a.get("stop_on_error", True):
                break
        return {"ok": all(x.get("ok") for x in out), "results": out}
    if name == "doc_inspect":
        return {"project": run("project.inspect"), "sequence": run("sequence.inspect"), "state": run("state.inspect")}
    if name == "project_inspect":
        return run("project.inspect")
    if name == "sequence_inspect":
        return run("sequence.inspect")
    if name == "media_import":
        return run("file.import", {"paths": a["paths"]})
    if name == "render_frame":
        return run("file.exportFrame", {"path": a["path"], "format": "png", "target": "program",
                                        "time": int(round(float(a["seconds"]) * TICKS_PER_SECOND))})
    if name == "ui_inspect":
        return rpc("ui.inspect")
    if name == "ui_screenshot":
        return rpc("ui.screenshot", {"path": a["path"]} if a.get("path") else {})
    return {"ok": False, "error": "unknown tool %s" % name}

for line in sys.stdin:
    if not line.strip():
        continue
    msg = json.loads(line)
    mid, method = msg.get("id"), msg.get("method")
    if mid is None:
        continue  # notification
    if method == "initialize":
        res = {"protocolVersion":"2024-11-05","capabilities":{"tools":{}},"serverInfo":{"name":"filmcraft-mac-bridge","version":"1.1"}}
    elif method == "tools/list":
        res = {"tools": TOOLS}
    elif method == "tools/call":
        p = msg.get("params", {})
        try:
            out = handle(p.get("name"), p.get("arguments") or {})
        except Exception as e:
            out = {"ok": False, "error": "FilmCraft control server unreachable or bad request: %s" % e}
        res = {"content": [{"type": "text", "text": json.dumps(out)}]}
    else:
        res = {}
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}) + "\n")
    sys.stdout.flush()
```

</details>

### Protocollo del server di controllo

Ogni richiesta è una riga JSON e deve contenere il campo `token`:

```json
{"id": 1, "token": "<token>", "method": "engine.execute", "params": {"command": "sequence.inspect", "params": {}}}
```

| Metodo | A cosa serve |
|---|---|
| `engine.execute` | Esegue qualunque comando del motore: `{command, params}` |
| `engine.commands` | Elenca i comandi registrati (748 nella 0.21.0) |
| `ui.inspect`, `ui.elements`, `ui.screenshot`, `ui.click`… | Stato e controllo dell'interfaccia |

I nomi dei tool MCP, come `project_inspect`, **non** sono metodi del server. Se il bridge li inoltra così come sono, FilmCraft risponde ``unknown method `project_inspect` ``. Il riferimento completo è [docs/control-protocol.md](https://github.com/storytold/filmcraft/blob/main/docs/control-protocol.md).

## 4. Configurazione di Kiro

File `~/.kiro/settings/mcp.json`, oppure `.kiro/settings/mcp.json` nel workspace:

```json
{
  "mcpServers": {
    "filmcraft-bridge": {
      "command": "python3",
      "args": ["-u", "/Users/<utente>/.kiro/filmcraft_mcp_bridge.py"],
      "env": { "FILMCRAFT_CONTROL_PORT": "9886" },
      "disabled": false,
      "autoApprove": [
        "command_list", "doc_inspect", "project_inspect",
        "sequence_inspect", "render_frame", "ui_inspect", "ui_screenshot"
      ],
      "timeout": 30000
    }
  }
}
```

`command_run`, `command_batch` e `media_import` modificano il progetto, quindi restano fuori da `autoApprove` e Kiro chiede conferma prima di eseguirli.

**Ogni volta che modifichi il bridge o riavvii FilmCraft dopo un errore, riavvia il server MCP.** Si fa dal pannello MCP Servers di Kiro, con il pulsante ↻ accanto a `filmcraft-bridge`. Kiro non lo riavvia da solo e continua a mostrare "Not connected" o la versione vecchia dello script.

Per provare il bridge senza Kiro:

```sh
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"project_inspect","arguments":{}}}' \
  | FILMCRAFT_CONTROL_PORT=9886 python3 ~/.kiro/filmcraft_mcp_bridge.py
```

## 5. Esempio: trailer iMovie di 70 secondi

Prompt usato in Kiro:

> Crea una sequenza 1920x1080 a 24 fps chiamata Trailer_Estate_2026 e monta un trailer in stile iMovie di circa 70 secondi usando command_batch per posizionare clip, carte titolo ("UN NUOVO INIZIO", "OLTRE L'ORIZZONTE", "LA SFIDA", "ESTATE 2026"), movimento Ken Burns e color grading Lumetri. Chiudi con Dip to Black e dissolvenza audio, poi mostrami 5 fotogrammi chiave con render_frame prima dell'export H.264.

Struttura ottenuta:

| Tempo | V1 | V2 |
|---|---|---|
| 0–4 s | Nero | UN NUOVO INIZIO |
| 4–19 s | 2 clip, 7–8 s ciascuna | |
| 19–23 s | Nero | OLTRE L'ORIZZONTE |
| 23–39 s | 2 clip, 8 s ciascuna | |
| 39–43 s | Nero | LA SFIDA |
| 43–64 s | 4 clip, 5–6 s ciascuna | |
| 64–70 s | Nero | ESTATE 2026 + Dip to Black |

A1 contiene la colonna sonora, tagliata a 70 s, con 0,5 s di dissolvenza in entrata e 3 s in uscita.

### Comandi usati

| Operazione | Comando | Parametri principali |
|---|---|---|
| Sequenza | `file.newSequence` | `name`, `width`, `height`, `fps: 24` (il predefinito è 23,976) |
| Sfondo nero | `file.newBlackVideo` | `seconds` |
| Clip | `timeline.place` | `item`, `track: "V1"`, `seconds`, `sourceIn`, `duration`, `audio: false` |
| Titoli | `graphics.newText` + `graphics.set` | `text`, `track: 1` (V2), `time` in tick, `seconds`, `size`, `fontStyle: "Bold"`; poi `align`, `tracking`, `fill_color` |
| Ken Burns | `effects.setParam` | `effect: "motion"`, `param: "scale"` o `"position"`, `time` in tick, `keyframe: true` |
| Lumetri | `lumetri.applyPreset` | `name: "Teal Shadows, Warm Skin"`, `clips` |
| Transizioni video | `sequence.applyVideoTransition` | `clip`, `effect: "cross_dissolve"` o `"dip_to_black"`, `edge`, `frames`, `align` |
| Dissolvenza audio | `sequence.applyAudioTransition` | `effect: "exponential_fade"`, `edge: "out"`, `frames: 72` |
| Fotogrammi | `file.exportFrame`, tramite `render_frame` | `path`, `time` |
| Export | `file.exportMedia` | `format: "h264"`, `h264Profile: "high"`, `bitrateKbps`, `audioCodec: "aac"`, `wait: false` |
| Avanzamento export | `jobs.list` | – |

Trova gli id esatti degli effetti con `effects.list {kind: "VideoTransition"}` e dei preset colore con `lumetri.presets`.

## 6. Aggiornare FilmCraft

Prima di installare una nuova versione:

1. **Copia i progetti** `.fcproj`. La 0.21.0 salva i progetti con lo schema 19 (la 0.20.1 usa il 17) e con i percorsi dei media relativi al file di progetto. Un progetto salvato con la 0.21.0 potrebbe non riaprirsi con la versione precedente.
2. **Tieni la versione precedente**, per esempio duplicandola come `/Applications/FilmCraft-0.20.1.app`, così puoi tornare indietro.
3. **Controlla il file scaricato** con `SHA256SUMS.txt` della release (`shasum -a 256 -c`) e la firma con `spctl -a -vv /Applications/FilmCraft.app` (deve risultare `Notarized Developer ID`).
4. Riavvia FilmCraft con il token e prova il bridge con il test della sezione 4.

Il protocollo di controllo della 0.21.0 è lo stesso della 0.20.1: il bridge di questa guida funziona senza modifiche. Nella 0.21.0, `engine.execute` non apre più finestre di dialogo; per esempio `sequence.settings {}` restituisce le impostazioni della sequenza.

## 7. Altre guide

- [Restauro di riversamenti Betamax/VHS](docs/restauro-betamax.md): come togliere neve, schermo blu e righe degli stacchi di pausa, e come sostituire l'audio rovinato con una traccia pulita sincronizzata anche quando il nastro gira a velocità diversa.
- [restauro-videocassette](https://github.com/sbonanno/restauro-videocassette): il metodo completo, in un repository separato. Analisi del riversamento, ricostruzione dei buchi audio senza traccia pulita, ritorno al 4:3, strumenti riutilizzabili e test automatici.

## 8. Problemi incontrati e soluzioni

| Sintomo | Causa | Soluzione |
|---|---|---|
| Kiro: `Not connected` / `Connection closed` | Nessun processo ascolta sulla porta. Il vecchio bridge, quando la connessione falliva, terminava | Avvia FilmCraft con token e `--control`, poi riavvia il server MCP |
| Avviso "server di controllo disattivato" | Manca `FILMCRAFT_CONTROL_TOKEN` | Sezione 1 |
| ``unknown method `project_inspect` `` | Il bridge inoltra i nomi dei tool MCP | Usa `engine.execute` (sezione 3) |
| Clip in posizioni sbagliate con `timeline.place` | `"time": {"seconds": N}` non viene interpretato come previsto | Passa `"seconds": N` al primo livello |
| Fotogramma del titolo tutto bianco o vuoto | Su una traccia senza video sotto, il PNG esce trasparente | Metti un nero (`file.newBlackVideo`) su V1 e i titoli su V2 |
| `render_frame`: `No such file or directory` | La cartella di destinazione non esiste | Creala prima con `mkdir -p` |
| L'export sembra bloccato | Con `wait: false` il comando ritorna subito | Controlla `jobs.list` finché `finished` è `true` |

**Tempi indicativi.** L'export H.264 del trailer (1680 fotogrammi, 1080p) ha richiesto circa 5 minuti e 40 secondi, a circa 4,9 fps, e ha prodotto un file di 131 MB.

## Sicurezza

- Il server di controllo ascolta solo su loopback (`127.0.0.1`). Qualunque processo locale che conosce il token può comunque pilotare FilmCraft.
- Per ogni sessione si consiglia un token nuovo. Rigeneralo comunque se pensi che sia stato esposto.
- Tieni attivo `--control` solo quando lo usi.
