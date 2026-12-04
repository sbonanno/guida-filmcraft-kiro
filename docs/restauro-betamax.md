# Restauro di riversamenti Betamax/VHS con FilmCraft e Kiro

Questa guida spiega come togliere i difetti lasciati dagli stacchi di pausa di un registratore a nastro e, se disponibile, come sostituire l'audio rovinato con una traccia pulita sincronizzata.

Il metodo completo, compresa la ricostruzione dei buchi audio quando non c'è una traccia pulita, è nel repository [restauro-videocassette](https://github.com/sbonanno/restauro-videocassette).

La procedura è stata provata su un video musicale di 2:50 riversato da Betamax (720×480, 25 fps). Comandi e script sono stati provati con FilmCraft 0.20.1 e 0.21.0 collegato a Kiro come descritto nel [README](../README.md).

## Il problema

Quando si metteva in pausa la registrazione, il nastro lasciava in ogni stacco una sequenza tipica di difetti:

| Fotogrammi | Cosa si vede |
|---|---|
| 1 | Una riga di **neve** |
| 1–8 | **Schermo blu o nero** del registratore in pausa |
| 2–5 | Immagine **strappata**, con righe orizzontali, mentre il segnale si riaggancia |

Sull'audio, nello stesso punto, si sente un picco di volume di una frazione di secondo.

I fotogrammi rovinati non si possono ricostruire. Si possono però togliere oppure coprire.

## Prima di iniziare: tagliare o coprire?

| Situazione | Tecnica |
|---|---|
| Si tiene l'audio originale | **Tagliare** i fotogrammi difettosi insieme all'audio. Ogni stacco si accorcia di 0,1–0,7 s e il picco audio sparisce con il taglio |
| Si sostituisce l'audio con una traccia pulita | **Coprire** i fotogrammi difettosi con fermi immagine, senza tagliare. La durata resta uguale, quindi la musica continua senza salti |

Nel caso provato, la canzone sul nastro era continua anche agli stacchi: durante la pausa non mancava musica, c'era solo il disturbo. Tagliare 128 fotogrammi avrebbe tolto 5,1 s di canzone, e con la traccia pulita si sarebbero sentiti 13 salti.

## Requisiti

- FilmCraft con il server di controllo attivo e il bridge MCP (vedi [README](../README.md)).
- Python 3 con `numpy` e `pillow`, meglio in un ambiente separato:

  ```sh
  python3 -m venv ~/.venv-restauro
  ~/.venv-restauro/bin/pip install numpy pillow
  ```

- `afconvert`, già incluso in macOS, per convertire l'audio in WAV.
- Gli script della cartella [`strumenti/`](../strumenti/):
  - `rileva_neve.py` misura la neve fotogramma per fotogramma;
  - `allinea_audio.py` calcola velocità e posizione della traccia pulita e verifica la sincronia.

## 1. Sequenza

```json
{"id": "file.newSequence", "params": {"name": "Restauro", "fromItem": 1}}
```

`fromItem` crea la sequenza con risoluzione e fotogrammi al secondo del file. Per leggere le impostazioni usa `sequence.inspect`, oppure `sequence.settings {}` dalla 0.21.0. Nella 0.20.1 `sequence.settings {}` apriva invece la finestra Impostazioni sequenza nell'app.

## 2. Trovare gli stacchi

**Rilevamento automatico.** Prima solo marker, senza tagliare:

```json
{"id": "clip.sceneEditDetection", "params": {"clips": [10], "sensitivity": 50, "minShotFrames": 12,
  "applyCuts": false, "generateMarkers": true, "wait": true}}
```

Il risultato `cuts` elenca i punti trovati, in tick. Il comando vuole almeno un'uscita tra `applyCuts`, `createSubclips` e `generateMarkers`. Una seconda passata a sensibilità 85 trova gli stacchi più deboli. Se non vuoi i marker doppi, annullala subito dopo con `edit.undo`, perché il risultato resta comunque nella risposta.

Gli stacchi di pausa compaiono in gruppi di 2–4 punti a meno di un secondo l'uno dall'altro. Un punto isolato di solito è un normale cambio di scena.

**Misura della neve** intorno a ogni gruppo, direttamente sul file sorgente:

```sh
~/.venv-restauro/bin/python strumenti/rileva_neve.py --elemento 1 --da 430 --a 475 --da 1350 --a 1372
```

Lo script segna `NEVE` (dettaglio più del doppio della mediana della zona), `VUOTO` (schermo pieno scuro o blu) e `SALTO` (grande differenza dal fotogramma precedente). Per ogni stacco la zona da togliere va dalla prima `NEVE` all'ultimo `SALTO` della ripartenza.

**Controllo a vista.** Esporta alcuni fotogrammi con `render_frame` e confronta. I numeri indicano sempre da dove iniziano e finiscono i difetti, ma conviene escludere i fotogrammi già puliti alla fine della ripartenza. Se tra due pause ravvicinate resta uno spezzone di pochi fotogrammi (sotto 0,3 s), toglilo insieme alle pause: altrimenti si vede come un lampo.

## 3a. Tagliare (audio originale)

Lavora dall'ultimo stacco al primo, così i numeri dei fotogrammi non si spostano. Per ogni zona da `s` a `e`:

```json
{"id": "sequence.addEditAllTracks", "params": {"time": "<(e+1) × tick per fotogramma>"}}
{"id": "sequence.addEditAllTracks", "params": {"time": "<s × tick per fotogramma>"}}
```

A 25 fps un fotogramma vale 10.160.640.000 tick. Poi elimina in un solo passo gli spezzoni isolati, video e audio:

```json
{"id": "timeline.delete", "params": {"clips": ["<id V1 e A1 delle zone>"], "ripple": true}}
```

Controlla con `sequence.inspect` che non restino buchi.

## 3b. Coprire (traccia pulita)

Dopo i tagli `addEditAllTracks`, elimina **solo il video** delle zone, senza ripple e senza le parti collegate:

```json
{"id": "timeline.delete", "params": {"clips": ["<id V1 delle zone>"], "ripple": false, "linked": false}}
```

In ogni buco di `L` fotogrammi metti due fermi immagine. Il primo è l'ultimo fotogramma buono prima della zona, il secondo il primo buono dopo:

```json
{"id": "timeline.place", "params": {"item": 1, "track": "V1", "seconds": "<s/fps>", "sourceIn": "<(s-1) tick>",
  "duration": "<metà di L>", "insert": false, "audio": false}}
{"id": "timeline.place", "params": {"item": 1, "track": "V1", "seconds": "<(s+metà)/fps>", "sourceIn": "<(e+1) tick>",
  "duration": "<resto di L>", "insert": false, "audio": false}}
{"id": "clip.frameHoldOptions", "params": {"clips": ["<id dei fermi>"], "enabled": true, "holdOn": "in"}}
{"id": "sequence.applyVideoTransition", "params": {"clip": "<id del secondo fermo>", "effect": "cross_dissolve",
  "edge": "in", "frames": "<L>", "align": "center"}}
```

Per zone di 1–3 fotogrammi basta un solo fermo, senza dissolvenza. Con `L` dispari FilmCraft accorcia la dissolvenza di un fotogramma, ma il risultato non cambia.

Se il fotogramma fermato ha ancora una riga, anticipa di un fotogramma l'inizio della clip e rimetti il fermo:

```json
{"id": "timeline.slip", "params": {"clip": "<id>", "deltaFrames": -1}}
{"id": "clip.frameHoldOptions", "params": {"clips": ["<id>"], "enabled": true, "holdOn": "in"}}
```

## 4. Traccia audio pulita

La traccia deve essere **la stessa registrazione** del nastro, per esempio il disco suonato in playback in TV. Una versione dal vivo o un remix non si allinea.

**Velocità.** I nastri raramente girano alla velocità giusta. Nel caso provato il nastro era più lento dell'1,7%, e la velocità variava un po' lungo la cassetta. Per questo `clip.synchronize {method: "audio"}` di FilmCraft non è adatto: confronta le tracce alla stessa velocità, dava sempre `reliable: false` e in alcuni casi ha spostato anche le clip di riferimento. Se lo provi, controlla `moved` nella risposta e annulla con `edit.undo`.

**Calcolo con lo script:**

```sh
afconvert -f WAVE -d LEI16@8000 -c 1 video.mp4 /tmp/nastro.wav
afconvert -f WAVE -d LEI16@8000 -c 1 traccia_pulita.mp3 /tmp/pulita.wav
~/.venv-restauro/bin/python strumenti/allinea_audio.py --nastro /tmp/nastro.wav --pulita /tmp/pulita.wav
```

Lo script stima la velocità media e misura lo scarto ogni secondo. Poi divide la traccia in tratti (uno ogni 45 s di default) con velocità leggermente diverse e senza salti tra un tratto e l'altro. Con `--nodi` scegli tu dove cambiare velocità, per esempio dove lo scarto cambia andamento. Se `ATTENZIONE: corrispondenza debole` compare, le due tracce probabilmente non sono la stessa registrazione.

Per ogni tratto stampa `nastro da`, `nastro a`, `pulita da` e `velocità`. Se hai tagliato l'inizio della sequenza (per esempio uno schermo vuoto), sottrai quei secondi da `nastro da` per ottenere la posizione sulla timeline.

**Posizionamento in FilmCraft.** Metti i tratti su A2 a velocità normale, con una durata sorgente pari a `(nastro a − nastro da) × velocità`. Poi applica la velocità, che li allunga fino alla durata giusta:

```json
{"id": "timeline.place", "params": {"item": "<traccia pulita>", "track": "A2", "seconds": "<posizione>",
  "sourceIn": "<pulita da in tick>", "duration": "<durata sorgente in tick>", "insert": false, "video": false}}
{"id": "clip.speedDuration", "params": {"clips": ["<id>"], "speed": "<velocità %>", "maintainPitch": true, "ripple": false}}
```

`maintainPitch: true` mantiene l'intonazione originale della traccia pulita.

FilmCraft arrotonda la durata a un fotogramma intero, quindi tra due tratti può restare un buco di circa 20 ms. Controlla con `sequence.inspect` e allunga il tratto precedente della differenza esatta in tick:

```json
{"id": "timeline.trim", "params": {"clip": "<id>", "edge": "out", "mode": "regular", "delta": "<tick>", "linked": false}}
```

Usa `timeline.trim`, non `trim.edit`: quest'ultimo seleziona solo i punti di montaggio, e la selezione va poi tolta con `trim.clear`.

Infine silenzia l'audio originale, senza cancellarlo:

```json
{"id": "timeline.setTrack", "params": {"track": "A1", "muted": true}}
```

## 5. Verifica della sincronia

Esporta il mix e confrontalo con l'audio del nastro:

```json
{"id": "file.exportMedia", "params": {"path": "/tmp/mix.wav", "format": "wav", "range": "entire", "wait": true}}
```

```sh
afconvert -f WAVE -d LEI16@8000 -c 1 /tmp/mix.wav /tmp/mix8k.wav
~/.venv-restauro/bin/python strumenti/allinea_audio.py --nastro /tmp/nastro.wav --verifica /tmp/mix8k.wav --spostamento 3.2
```

`--spostamento` indica i secondi tagliati all'inizio della sequenza. Uno scarto entro ±40 ms non si nota.

## 6. Export

```json
{"id": "file.exportMedia", "params": {"path": "~/Desktop/restaurato.mp4", "format": "h264", "h264Profile": "high",
  "width": 720, "height": 480, "fps": 25, "bitrateKbps": 6000, "bitrateMode": "vbr1Pass", "audioCodec": "aac",
  "range": "entire", "wait": false}}
```

Con `wait: false` controlla l'avanzamento con `jobs.list`. Il video di prova (2:47) si esporta in circa un minuto.

Se nelle scene in movimento i bordi mostrano righette orizzontali sfalsate (interlacciamento), applica prima il deinterlacciamento. Nel caso provato non è servito, quindi questo comando non è stato verificato:

```json
{"id": "clip.fieldOptions", "params": {"clips": ["<id>"], "processing": "alwaysDeinterlace"}}
```

## Risultati del caso provato

| | |
|---|---|
| Stacchi di pausa | 13, da 2 a 18 fotogrammi ciascuno, per 128 fotogrammi (5,1 s) |
| Copertura | Fermi immagine con dissolvenza; il fermo più lungo dura 0,72 s |
| Velocità del nastro rispetto alla traccia pulita | 98,12–98,97%, in 4 tratti |
| Errore residuo del calcolo | mediana 8 ms, 95% entro 37 ms |
| Sincronia verificata sul mix | scarto mediano +10 ms |
| Inizio | Schermo verde accorciato a 1 s prima della musica |
| Fine | Ultimi 6,7 s in silenzio, dopo la fine della canzone |

## Limiti

- Si correggono solo i difetti degli stacchi. Il rumore di fondo del nastro, le righe e il colore che sbava nel resto del video restano.
- I fermi immagine si notano nelle scene con molto movimento. Sotto mezzo secondo, con la dissolvenza, di solito passano inosservati.
- `clip.sceneEditDetection` può non vedere uno stacco senza schermo blu. Riguarda il video a velocità normale prima dell'export.
