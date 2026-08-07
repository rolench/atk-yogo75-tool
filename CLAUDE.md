# CLAUDE.md

Istruzioni per Claude Code su questo repo. Il `README.md` è la
documentazione completa (protocollo, hook, misure); qui c'è solo ciò che
serve per lavorarci senza rompere nulla.

## Cos'è

Toolkit per pilotare lo schermino a matrice di punti 6x6 della tastiera
ATK Yogo 75 Pro, e animarlo dagli hook di Claude Code. Il protocollo HID è
stato reverse-engineerato da catture Wireshark reali ed è **confermato su
hardware**; non va "reinventato", è documentato in `docs/00_plan.md`.

## Vincolo che spiega quasi tutta l'architettura

La tastiera è un dispositivo **Windows**, ma Claude Code gira in **WSL**,
che non ha né passthrough USB né stack Bluetooth. Quindi:

- gli script che parlano con la tastiera vanno eseguiti con `python.exe`
  (Python di Windows), non con `python3` di WSL — da WSL funziona passando
  il percorso convertito con `wslpath -w`;
- `pip install hidapi Pillow` deve stare **sul Python di Windows**.

```bash
python.exe scripts/check_channel.py          # il canale è raggiungibile?
python.exe scripts/atk_anim.py rainbow --duration 3
cd scripts && python.exe send_image.py --selftest   # verifica il protocollo, senza hardware
```

## Cose che sembrano bug e non lo sono

- **Un ACK non prova che si veda qualcosa.** Il firmware conferma i
  pacchetti anche a schermo spento. Se "non si vede niente", controlla in
  ATK HUB: luminosità dello schermino > 0 e preset del LED matrix su
  "Custom". Negli altri 12 preset il firmware ignora il nostro buffer.
- **In Bluetooth non funziona, ed è definitivo.** La tastiera non espone
  alcuna collection vendor via BLE HID-over-GATT (lo conferma anche ATK HUB,
  che pretende il cavo). Gli hook restano silenziosi di proposito.
- **Una animazione attiva = due processi `python.exe`.** L'alias di
  WindowsApps lascia uno stub come padre. Contarli ingenuamente fa sembrare
  che la preemption sia rotta.
- **In BLE Windows riporta il device come `0000:0000`**, non col VID ATK
  `0x373B`. Filtrare sul solo VID fa concludere "tastiera non trovata"
  mentre sta scrivendo benissimo.

## Regole di lavoro

- **Misura, non stimare.** Ogni numero nel README viene da una misura reale
  su questa macchina. Se aggiungi un'affermazione di performance, misurala.
- **Attenzione a rompere lo schermino.** Un bug nel contatore di sequenza
  una volta l'ha bloccato (rimedio: factory reset `FN+ESC+Backspace` per 5
  secondi). `send_image.py` verifica un ACK per ogni pacchetto e si ferma
  alla prima anomalia: non aggirare quel controllo.
- **Gli hook non devono mai rompere la sessione**: sempre staccati, sempre
  `exit 0`, mai output su stdout (su alcuni eventi finirebbe nel contesto
  del modello, e un exit ≠ 0 manderebbe lo stderr al modello).
- **Niente percorsi assoluti personali**: `hooks/atk-hook.sh` si risolve da
  solo rispetto alla propria posizione. L'unico percorso da adattare è
  quello dentro `~/.claude/settings.json`.

## Diagnostica

`touch .state/debug` attiva la tracciatura degli hook in `.state/hook.log`
(`timestamp evento animazione sessione`). Serve a capire quale evento ha
acceso lo schermino, visto che quando la noti l'hook è già finito.
