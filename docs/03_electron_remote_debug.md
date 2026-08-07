# Intercettare ATK HUB (Electron) via remote debugging (metodo preferito)

## Perché questo metodo invece di Wireshark

Analizzando il bundle JS pubblico di hub.atk.pro (la versione web di ATK HUB)
ho scoperto che:

- Vendor ID ATK = **14139 (0x373B)**, canale di configurazione vendor-specific
  su usagePage **0xFF60 (65376)**, usage **0x61 (97)**.
- Esiste una libreria di framing generica condivisa da tutti i prodotti ATK
  con report HID da **64 byte**, retry=10, timeout=100ms, con un frame index,
  un meccanismo di ACK e un checksum (nomi trovati nel codice:
  `splitFrame`, `extractFrameData`, `isAckFrame`, `setChecksum`).
- La logica di codifica immagine (`getLcdProfile`, `buildStaticImagePixelData`,
  `writeDynamicImagePixelData`, `generateDynamicImageFileHeader`,
  `getDynamicImageFrameSize`) sembra vivere nello stesso bundle JS condiviso
  tra la versione web e quella desktop (Electron).
- La versione web pura (browser normale) **non riesce a parlare con
  l'hardware**: usa un oggetto `HostServices` che, fuori da Electron, è solo
  un fallback che rifiuta tutto ("HostServices not initialized, using
  fallback"). La build desktop invece inietta un vero bridge IPC verso il
  processo Electron principale, che parla con l'hardware per davvero.

Quindi: **la stessa logica di codifica immagine che vogliamo osservare gira
dentro ATK HUB desktop**, nel suo processo "renderer" (che è essenzialmente
Chrome). Se apriamo una connessione DevTools verso quel renderer, possiamo
intercettare le chiamate IPC/HID direttamente dal vero software, mentre lo
usi normalmente tu - senza Wireshark, senza USBPcap.

## Passaggi

### 1. Trova l'eseguibile di ATK HUB

Di solito qualcosa come:
```
C:\Users\<TUO-UTENTE>\AppData\Local\Programs\ATK HUB\ATK HUB.exe
```
Verifica il nome esatto del file `.exe` in quella cartella (fammi sapere
cosa trovi se non è ovvio).

### 2. Chiudi ATK HUB completamente

Controlla anche l'icona nella system tray (barra in basso a destra) e fai
"Esci"/"Quit", non solo chiudere la finestra.

### 3. Rilancialo con il debugging remoto attivo

Apri PowerShell (non serve amministratore) e lancia:
```
& "C:\Users\<TUO-UTENTE>\AppData\Local\Programs\ATK HUB\ATK HUB.exe" --remote-debugging-port=9222
```
L'app dovrebbe aprirsi normalmente (nessuna differenza visibile).

### 4. Verifica che il debugging sia attivo

Sempre in PowerShell:
```
curl http://localhost:9222/json/version
```
Se risponde con un JSON (es. con "Browser": "Chrome/...") allora funziona.
Incollami l'output.

### 5. Verifica che io possa raggiungerlo da WSL

Da WSL provo io stesso a connettermi. Se WSL non riesce a raggiungere
`localhost:9222` di Windows (dipende dalla versione di WSL/rete), potrebbe
servire:
```
curl http://localhost:9222/json/version
```
lanciato da dentro WSL per test, oppure ti chiederò l'IP host Windows.

### 6. Uso normale dell'app mentre sono collegato

Una volta collegato al renderer via CDP, ti chiederò di:
- Aprire la sezione schermino pixel in ATK HUB
- Cambiare animazione / provare a modificare qualcosa

Io intanto registro ogni chiamata HID/IPC osservabile lato JS.

## Nota di sicurezza

`--remote-debugging-port` espone un endpoint di debug **senza autenticazione**
sulla porta scelta. Va bene per una sessione di reverse engineering locale e
temporanea, ma non lasciarlo aperto più del necessario: chiudi l'app (e
riaprila normalmente, senza il flag) quando abbiamo finito.
