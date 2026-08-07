# ATK Yogo 75 Pro — Custom Pixel Screen Animation Tool

Toolkit per caricare animazioni custom sullo schermino pixel (6x6) della
ATK Yogo 75 Pro, dato che ATK HUB permette solo poche animazioni preset e
VIA non è supportato per questo modello.

## Stato: FUNZIONANTE — verificato su hardware reale

Protocollo reverse-engineered da cattura Wireshark reale, verificato
byte-per-byte (`send_image.py --selftest`) e **testato con successo sulla
tastiera vera** (schermo acceso in verde pieno tramite `send_image.py`).

| Componente | Stato | File |
|---|---|---|
| Invio immagine statica custom via HID | ✅ **Funzionante, testato su hardware reale** | `scripts/send_image.py` |
| Riproduzione animazione (GIF) via HID | ✅ **Funzionante** (loop lato host, vedi limitazioni sotto) | `scripts/send_animation.py` |
| Animazioni procedurali brevi per hook Claude Code | ✅ **Funzionante, viste sullo schermino reale** | `scripts/atk_anim.py` |
| Lancio non bloccante da hook Claude Code | ✅ Funzionante (poche decine di ms per hook) | `hooks/atk-hook.sh` |
| Coordinamento tra più sessioni Claude aperte | ✅ Funzionante, testato con 2 sessioni | `.state/sessions/` |
| Conversione immagine/GIF → pixel raw (per usi generici) | ✅ Funzionante, testato | `scripts/image_to_frames.py` |
| Enumerazione dispositivi HID | ✅ Funzionante | `scripts/find_device.py` |
| Diagnostico "il canale è raggiungibile?" (USB vs BT) | ✅ Funzionante, usato per il verdetto BT | `scripts/check_channel.py` |
| Analisi cattura Wireshark → pacchetti HID | ✅ Funzionante | `scripts/analyze_capture.py` |
| Parsing log console (hook IPC su ATK HUB) | ✅ Funzionante | `scripts/parse_ipc_log.py` |

Dati confermati:
- Vendor ID ATK: **0x373B (14139)**, PID Yogo 75 Pro: **0x119B**
- Canale di configurazione: usagePage **0xFF60**, usage **0x61** (interface 1)
- Schermino: griglia **6x6**, **RGB888 row-major**, 108 byte totali
- Protocollo HID completo documentato in `docs/00_plan.md`

## Limitazioni note

- **Nessun comando firmware per animazioni multi-frame** è stato ancora
  trovato: `send_animation.py` "anima" riinviando ogni frame in sequenza
  con i tempi giusti, quindi lo script deve restare in esecuzione. Appena
  lo chiudi, resta visibile l'ultimo frame inviato.
- **Occhio al reset**: durante lo sviluppo un tentativo con un bug nel
  contatore di sequenza ha bloccato lo schermino (tastiera e retroilluminazione
  restavano funzionanti). Risolto con **factory reset** (`FN+ESC+Backspace`
  per 5 secondi). Lo script ora verifica un ACK ad ogni pacchetto e si
  ferma subito in caso di anomalia, ma se dovesse ribloccarsi di nuovo
  questo è il rimedio.
- Non validato ancora: immagini con trasparenza, dimensioni diverse da 6x6
  in input (vengono comunque ridimensionate automaticamente).
- **Perché non si vede niente pur avendo gli ACK**: i pacchetti vengono
  accettati e confermati dal firmware anche quando lo schermino non li
  disegna, quindi un ACK non prova nulla di visivo. Due prerequisiti, da
  impostare in ATK HUB e **confermati sul campo** (2026-08-06: con
  entrambi sistemati le animazioni si sono viste tutte):
  (1) **luminosità dello schermino > 0**, (2) **preset del LED matrix su
  "Custom"** — negli altri 12 preset il firmware disegna la propria
  animazione e ignora il buffer che scriviamo.
- **Solo USB: in Bluetooth NON funziona** (verificato 2026-08-06 con
  `scripts/check_channel.py`, tastiera realmente connessa in BT e
  funzionante come tastiera). Confronto diretto:

  | Trasporto | Collection HID esposte | Canale vendor `0xFF60/0x61` |
  |---|---|---|
  | USB | 7 (incluse `0xFF60` e `0xFF00`) | ✅ presente, ping ACK |
  | Bluetooth | 5 (2× tastiera, mouse, system, consumer) | ❌ **assente** |

  In BT la tastiera arriva tramite il servizio standard BLE HID-over-GATT
  (UUID `00001812-…`) e **non espone alcuna collection vendor**: nessuna
  `0xFF60`, nemmeno la `0xFF00` che in USB c'è. Non è un problema di
  permessi o di driver, quel canale proprio non esiste da quel lato, quindi
  lo schermino non è pilotabile via Bluetooth. Gli hook restano silenziosi
  (senza errori), come da progetto.

  Nota per chi ripete il test: in BLE Windows riporta il dispositivo come
  `0000:0000`, non con il VID ATK `0x373B`. Un filtro sul solo VID fa
  concludere "tastiera non trovata" mentre in realtà è connessa e scrive —
  `check_channel.py` la riconosce anche dal nome prodotto.

  Confermato anche dal produttore: **ATK HUB stesso pretende il cavo**, non
  configura la tastiera in Bluetooth. Quindi non esiste nemmeno un servizio
  GATT proprietario da reverse-engineerare: quella pista è chiusa.

  Sulla tastiera si possono comunque ciclare a mano i preset di animazione
  con le combinazioni di tasti, ma **solo a mano**: quelle combinazioni le
  elabora il firmware, l'host non può inviarle.

  **Costo dell'assenza, azzerato**: scoprire che il canale non c'è costa
  ~0,9 s di avvio Python, e senza contromisure quel prezzo si pagherebbe a
  ogni singolo prompt per tutta una sessione in Bluetooth. Il player quindi
  lascia un marker `.state/no-device` e l'hook lo rispetta per **60 s**,
  saltando del tutto il lancio. Verificato in BT reale: dopo il primo
  tentativo, **zero processi avviati**; allo scadere del minuto riprova, così
  ricollegando il cavo le animazioni tornano da sole senza fare niente.
- Il canale regge **~228 frame/s** (misurato: 60 frame in 0.26s), quindi i
  20 fps usati dalle animazioni sono ampiamente sotto il limite.

## Uso

```bash
# immagine statica
python3 scripts/send_image.py mia_immagine.png --pid 0x119b

# animazione (GIF), riproduzione in loop finché non premi Ctrl+C
python3 scripts/send_animation.py mia_animazione.gif --pid 0x119b

# una sola riproduzione
python3 scripts/send_animation.py mia_animazione.gif --pid 0x119b --once

# animazione procedurale breve (quelle usate dagli hook)
python3 scripts/atk_anim.py think --duration 3
python3 scripts/atk_anim.py rainbow --duration 2   # test "è viva?"
```

## Hook Claude Code

`hooks/atk-hook.sh <animazione> [secondi] [ripetizioni] [flag...]` lancia
un'animazione in modo fire-and-forget: parte staccata (`setsid` + redirect
di tutti e tre gli stream) e lo script torna in poche decine di ms, così la
sessione non rallenta mai. I redirect servono: senza, Claude Code
resterebbe in attesa sulle pipe ereditate anche dopo il `setsid`. Se
la tastiera è assente/addormentata/su Bluetooth l'errore viene ingoiato e
l'uscita è comunque 0: un hook non deve mai rompere la sessione.

### Attivarli e disattivarli

Vanno dichiarati in `~/.claude/settings.json`, sotto la chiave `hooks`.
**Adatta il percorso** a dove hai clonato il repo — è l'unico percorso da
sistemare a mano, lo script poi si risolve da solo:

```json
{
  "hooks": {
    "SessionStart":     [{"hooks": [{"type": "command", "command": "bash /percorso/del/repo/hooks/atk-hook.sh rainbow 4"}]}],
    "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "bash /percorso/del/repo/hooks/atk-hook.sh reasoning 300 1 --register"}]}],
    "Stop":             [{"hooks": [{"type": "command", "command": "bash /percorso/del/repo/hooks/atk-hook.sh done 2 2 --unregister --resume-if-busy"}]}],
    "SessionEnd":       [{"hooks": [{"type": "command", "command": "bash /percorso/del/repo/hooks/atk-hook.sh unregister"}]}]
  }
}
```

Diventano attivi al riavvio di Claude Code, o aprendo `/hooks` una volta.
Per disattivarli basta togliere la chiave `hooks`: gli script restano al
loro posto e continuano a funzionare da riga di comando.

Cosa fa ciascuno:

| Evento | Comando | Significato |
|---|---|---|
| `SessionStart` | `rainbow 4` | sessione aperta |
| `UserPromptSubmit` | `reasoning 300 1 --register` | onda arancione: sto ragionando |
| `Stop` | `done 2 2 --unregister --resume-if-busy` | spunta verde: finito |
| `SessionEnd` | `unregister` | pulizia del registro, nessuna animazione |

`hooks/atk-hook.sh <animazione> [secondi] [ripetizioni]`. Per allungare
un'animazione ci sono due leve, e non sono intercambiabili: **la durata**
va bene per quelle cicliche (`rainbow`, `reasoning`), mentre per
quelle che raccontano qualcosa e finiscono (`done`) conviene **ripeterle** —
stirare la spunta la fa solo sembrare rallentata, disegnarla due volte
legge come una conferma decisa.

Nota sui tempi: ogni lancio ha ~1,2 s di overhead fisso prima che il primo
frame compaia (0,54 s di avvio di Python su Windows, più import di PIL/hid,
apertura del device e ping). La durata richiesta è quella dell'animazione,
non del processo. Irrilevante per gli hook, che sono staccati.

Animazioni disponibili: `reasoning`, `think`, `done`, `error`, `run`, `rainbow`.

`reasoning` dura **300 s non perché duri davvero 300 s**, ma perché deve
coprire tutto il turno: l'onda parte quando invii il prompt e viene
interrotta dallo `Stop` che disegna la spunta. I 300 s sono solo il tetto
di sicurezza se lo `Stop` non arrivasse mai (crash della sessione).
Verificato: lanciata a 60 s e interrotta da `done`, il processo esce subito.

### Chi comanda lo schermino: il claim file

Gli hook possono scattare a raffica, quindi `atk_anim.py` usa un
**claim file** (`%TEMP%/atk_yogo75_anim.claim`): ogni run rivendica la
proprietà con un token univoco e si autointerrompe appena un run più
recente subentra. Senza questo le animazioni si accodrebbero e lo
schermino resterebbe indietro di secondi rispetto a cosa sta facendo
Claude. Solo chi possiede ancora il claim spegne lo schermo alla fine, così
un'animazione vecchia che finisce non cancella il frame appena disegnato da
una nuova.

Verificato lanciandone tre simultanee: due escono con `preempted`, una con
`ok`, tutte con exit 0. La sovrapposizione dura meno di un frame (~50 ms) e
ogni frame riscrive tutti i 108 byte, quindi un eventuale frame sporco si
autocorregge subito dopo. Nessun rischio di ribloccare lo schermino.

> **Trappola di misura**: `python.exe` in WindowsApps è un alias che lascia
> un processo stub come padre di quello vero, quindi **una** animazione
> attiva compare come **due** processi. Contarli ingenuamente fa sembrare
> che la preemption non funzioni. Conta i processi filtrando la command
> line, e ricorda il fattore 2.

### Più sessioni Claude in parallelo: il registro delle sessioni

Il claim file da solo non basta con più sessioni aperte, perché non sa da
quale sessione arriva un evento. Senza contromisure succedeva questo:

- la sessione B che riceve un prompt interrompe l'onda della sessione A: A
  sta ancora lavorando ma lo schermo racconta B, e l'onda di A non riparte;
- caso peggiore, **A finisce, disegna la spunta e spegne lo schermo mentre B
  sta ancora ragionando** — nero fino al prossimo evento di B, che se B sta
  solo eseguendo non arriva finché non ha finito.

La soluzione è un **registro delle sessioni attive**: una directory
`.state/sessions/` con un file vuoto per ogni sessione mid-turn.

- `UserPromptSubmit` registra la sessione, `Stop` la cancella.
- `Stop` spegne lo schermo **solo se il registro è vuoto**. Se qualcun altro
  sta ancora lavorando, dopo la spunta **rimette l'onda** invece di lasciare
  il nero, che si leggerebbe erroneamente come "non sta girando niente".
- `SessionEnd` ripulisce la voce se la sessione si chiude a metà turno.

Due dettagli non ovvi, entrambi nati da problemi reali:

1. **Il registro sta nel repo, non in `%TEMP%`.** Così lo vedono sia Python
   su Windows (attraverso il proprio path UNC) sia bash in WSL, e l'hook
   `SessionEnd` può cancellare un file con `rm` senza pagare mezzo secondo
   di avvio di Python. Il claim file invece resta in `%TEMP%`: viene letto e
   scritto 20 volte al secondo e vuole disco locale veloce.
2. **Registrazione e cancellazione avvengono in bash, non nel player.** Il
   player parte ~1 s dopo l'evento; un turno molto breve poteva far arrivare
   l'`unregister` dello `Stop` prima che il `register` fosse atterrato,
   lasciando una voce fantasma che teneva lo schermo acceso fino alla
   scadenza del TTL. Farlo in bash mantiene i due eventi nell'ordine vero.

Contro le sessioni che muoiono senza `Stop` c'è un **TTL di 900 s**: una
registrazione copre un solo turno, già limitato a 300 s dall'hook, quindi
tutto ciò che è più vecchio è per definizione spazzatura.

### Capire quale evento ha acceso lo schermino

Quando noti un'animazione, l'hook che l'ha lanciata è già finito da un pezzo,
quindi non c'è modo di risalirci a posteriori. Per questo c'è una
tracciatura opzionale:

```bash
touch .state/debug     # attiva
tail -f .state/hook.log
rm .state/debug        # disattiva
```

Ogni riga è `timestamp evento animazione sessione`. È spenta di default e
quando è accesa non costa nulla di misurabile: usa `$EPOCHSECONDS` invece di
`date(1)` proprio per non aggiungere un processo.

Un'animazione può partire **senza che tu abbia scritto niente**, ed è il
comportamento voluto:

- `Stop` con `--resume-if-busy` → `reasoning` (arancione, onda): se **un'altra
  sessione** sta ancora lavorando, alla fine del tuo turno l'onda viene
  rimessa al posto del nero. Con una sola sessione aperta non succede mai.

### Luminosità e batteria

Ci sono **due manopole in cascata**, e conviene sapere quale fa cosa:

1. Lo slider di luminosità dello schermino in **ATK HUB**: è un livello
   master applicato dal firmware sopra qualunque valore inviamo. A zero non
   si vede nulla, qualunque cosa mandiamo (è stato il primo intoppo).
2. Il flag **`--brightness 0.0-1.0`** del player: scala linearmente ogni
   canale RGB prima dell'invio. Non è una curva percettiva, è un taglio
   reale della corrente dei LED — a 0.25 il pixel `(255,115,0)` parte come
   `(63,28,0)`.

```bash
python3 scripts/atk_anim.py rainbow --duration 3 --brightness 0.25
```

Sul consumo in **Bluetooth** (in USB la questione non si pone, è alimentata
dal bus) le voci sono due:

- **Corrente dei LED**, la dominante. Alcune animazioni accendono tutti e 36
  i pixel al massimo (`error`), altre pochissimi (`reasoning` tra
  un'onda e l'altra tiene solo 4 pixel fiochi). `--brightness` agisce
  direttamente qui.
- **Tempo di radio attiva**: 20 fps × 2 pacchetti = 40 report al secondo per
  tutta la durata del turno, che tengono sveglio il collegamento BLE.
  `--fps 10` lo dimezza e su 6x6 la differenza visiva è minima.

**Quello che non so, e non fingo di sapere**: quanti mAh costi davvero.
La tastiera non espone alcuna proprietà di batteria leggibile da Windows
(verificato: `DEVPKEY_Bluetooth_*` non include il livello), quindi non c'è
modo di misurarlo da qui. ATK HUB però mostra la percentuale di batteria,
quindi un comando vendor per leggerla **esiste** ed è catturabile con lo
stesso metodo con cui abbiamo ricavato il protocollo dello schermino: quella
è la strada se un giorno vuoi numeri veri invece di stime.

### Quanto costa

Tutto misurato su questa macchina, non stimato:

| Cosa | Costo |
|---|---|
| Latenza aggiunta alla sessione da un hook | **30–160 ms**, cala a regime (è tutto spawn del processo Windows) |
| Hook mentre la tastiera è in Bluetooth | **~50 ms, nessun processo avviato** (marker `no-device`) |
| Latenza dell'hook `SessionEnd` (solo `rm`) | **0,00 s** (nessun processo Windows) |
| Parsing del `session_id` da stdin | **0,00 s** (solo builtin bash) |
| CPU dell'onda mentre gira, a 20 fps | **3,8% di un core** |
| RAM del processo player | **21,8 MB** |
| Ritardo prima del primo frame | ~1,2 s (0,54 s di avvio Python + import PIL/hid + apertura device) |

Se volessi alleggerire ulteriormente, la leva è `--fps` (a 10 fps il costo
si dimezza e a 6x6 la differenza si nota poco).

**Gli hook non consumano token.** Sono di tipo `command`: Claude Code esegue
un comando di shell e non coinvolge il modello. Consumerebbero token solo
gli hook di tipo `prompt` o `agent`, che qui non usiamo. In più questi
scrivono zero su stdout ed escono sempre 0, quindi non finisce nulla nel
contesto: alcuni eventi (`UserPromptSubmit`) inietterebbero l'output
dell'hook nel contesto del modello, e un'uscita diversa da 0 farebbe
arrivare lo stderr al modello. Silenzio ed exit 0 evitano entrambe le cose.

Va eseguito su Windows (dove è collegata la tastiera), con `pip install
hidapi Pillow`. Da WSL i file sono raggiungibili come
`\\wsl.localhost\<DISTRO>\<percorso-del-repo>\...` (il valore esatto lo
stampa `wslpath -w "$PWD"`).
