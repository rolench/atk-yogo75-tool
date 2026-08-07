# ATK Yogo 75 Pro - Custom Pixel Screen Animation Tool

## Obiettivo
Sostituire/estendere ATK HUB per caricare animazioni custom sullo schermino
pixel della tastiera, dato che VIA non è supportato dal firmware.

## Setup
- Tastiera collegata via USB a un PC Windows.
- ATK HUB installato in `C:\Users\<TUO-UTENTE>\AppData\Local\Programs\ATK HUB`.
- Sessione di lavoro: WSL sullo stesso PC (questo ambiente).
- Nessuna cattura USB fatta finora: si parte da zero.

## Piano
1. **Identificazione dispositivo**: VID/PID della tastiera (Device Manager /
   `usbipd list` su Windows).
2. **Cattura protocollo**: Wireshark + USBPcap su Windows, catturando il
   traffico HID mentre si usa ATK HUB per cambiare/caricare un'animazione
   sullo schermino.
3. **Analisi**: portare il `.pcapng` in WSL (`/mnt/c/...`) e analizzarlo con
   `tshark`/scapy per isolare i report HID (Report ID, lunghezza, struttura),
   distinguendo comandi di controllo (es. "seleziona slot animazione",
   "avvia upload") dai pacchetti dati (i singoli frame/pixel).
4. **Deduzione formato immagine**: capire risoluzione dello schermino,
   profondità colore (1bit/RGB/palette), ordine byte, eventuale
   compressione, chunking se un frame supera la dimensione di un report HID.
5. **Prototipo Python**: script che usa `hidapi`/`hid` per riprodurre i
   comandi e inviare un'immagine/animazione generata da noi.
6. **Tool finale**: "softwarino" con:
   - conversione immagine/GIF -> formato nativo dello schermino
   - upload via USB HID
   - eventualmente gestione multi-frame/animazioni con timing custom

## Scoperte da analisi statica del bundle JS pubblico (hub.atk.pro)

Fonte: `https://bpcdn.atkgear.com/hub-v3/production/3.2.14/static/index-C63sa-0R.js`
(bundle minificato/offuscato, ma con alcuni nomi di funzione/stringhe
leggibili nell'array di deobfuscation).

- **Vendor ID ATK = 14139 (0x373B)**
- Canale di configurazione vendor-specific: **usagePage 0xFF60 (65376),
  usage 0x61 (97)**
- Libreria di framing HID generica condivisa da tutti i prodotti ATK:
  - report da **64 byte** (`maxPayloadLength:64`)
  - `maxByteSize:20`, `timeout:100`ms, `retries:10`
  - meccanismo a frame con indice, ACK (`isAckFrame`) e checksum
    (`setChecksum`, errore visto nei log: "校验和错误: 期望..." = "checksum
    error: expected...")
  - funzioni: `splitFrame`, `extractFrameData`, `sendReport`
- Logica specifica schermino pixel (nomi trovati, non ancora decodificati
  byte-per-byte): `getLcdProfile`, `getDynamicImageMetadata`,
  `getDynamicImageFrameSize`, `buildStaticImagePixelData`,
  `writeStaticImagePixelData`/`_writeStaticImagePixelData`,
  `writeDynamicImagePixelData`/`_writeDynamicImagePixelData`,
  `generateDynamicImageFileHeader`, `readStaticImagePixelData`,
  `readLcdDynamicImagePixelData`. Menzionano formati "CompressedGif" e
  "Uncompressed".
- **Risoluzione schermino Yogo 75 Pro: 6x6 pixel** (da materiale
  marketing/Kickstarter).
- La versione **web** (hub.atk.pro) in un browser normale non riesce a
  parlare con l'hardware: usa un oggetto `HostServices` che fuori da
  Electron è solo un fallback ("HostServices not initialized, using
  fallback") — richiede il bridge IPC iniettato dalla build **desktop
  Electron** (cio che l'utente ha già installato come "ATK HUB").
  Verificato con un harness Playwright + mock di `navigator.hid`
  (`webhid-harness/explore.js`): `requestDevice`/`getDevices` non vengono
  mai chiamati, il flusso reale passa da `deviceSelector.selectDevice()`
  dell'oggetto HostServices.
- **Conclusione**: la via più diretta per ottenere i byte esatti è agganciare
  DevTools al renderer della vera app Electron ATK HUB via
  `--remote-debugging-port`, non catturare USB via Wireshark (vedi
  `docs/03_electron_remote_debug.md`).

## Protocollo CONFERMATO (da cattura Wireshark reale, verificato byte-per-byte)

Cattura: `captures/yogo_custom.pcap` — disegno di una piccola forma rossa
(RGB 245,34,45) nel "Dot Matrix Screen Editor" di ATK HUB.
Verifica automatica: `python3 scripts/send_image.py --selftest` (PASSED).

- Schermino: griglia **6x6**, **row-major**, **3 byte RGB888 per pixel**
  = **108 byte totali** per un'immagine statica completa.
- Ogni comando è un HID output report da **64 byte**:
  ```
  byte0:    0xaa                    magic
  byte1:    0x3b                    comando "scrivi chunk immagine dot-matrix"
  byte2:    offset (byte low)       offset nel buffer 108 byte (0 o 56 qui)
  byte3:    offset (byte high)      0x00 per questa dimensione di immagine
  byte4:    0x38 (56)               costante = capacità chunk, non lunghezza reale rimasta
  byte5:    contatore sequenza      incrementa ad ogni pacchetto della sessione (qualsiasi valore crescente va bene)
  byte6:    0x00                    riservato
  byte7:    0x00 richiesta / 0x55 risposta   flag ACK (il device rispecchia il pacchetto)
  byte8-63: 56 byte di payload      dati pixel di questo chunk (ultimo chunk paddato con zeri)
  ```
- 108 byte > 56, quindi servono **2 chunk** (offset 0 e offset 56).
- Nessun comando di "commit" esplicito osservato: ogni chunk scritto
  aggiorna subito lo schermo (ATK HUB mostra un'anteprima live mentre disegni).
- C'è anche un comando "ping"/handshake `0x10` (payload tutto zero) visto
  prima delle scritture — probabilmente un keepalive di sessione, non
  strettamente confermato come necessario prima di scrivere.
- Non ancora reverse-engineered: upload di **animazioni multi-frame** (GIF).
  Probabile comando diverso (i nomi di funzione trovati nel JS suggerivano
  `writeDynamicImagePixelData` separato da quello statico) — servirà una
  nuova cattura mirata se si vuole andare oltre l'immagine statica.

## Stato
- [x] Vendor ID noto (0x373B / 14139), usagePage/usage del canale config noti
- [x] Risoluzione schermino nota (6x6)
- [x] Struttura generica del framing HID compresa (report 64B, retry/ACK/checksum)
- [x] **Comandi esatti per scrivere un'immagine statica custom — verificati byte-per-byte**
- [x] **Formato pixel esatto: RGB888 row-major, 108 byte** — verificato
- [x] **`scripts/send_image.py` — implementazione completa, self-test passato**
- [ ] PID esatto Yogo 75 Pro (da Device Manager, serve solo per il collegamento HID vero)
- [ ] Test su hardware reale (va eseguito su Windows, dove è collegata la tastiera)
- [ ] Upload animazioni multi-frame (GIF) — non ancora reverse-engineered
