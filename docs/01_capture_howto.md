# Come catturare il traffico USB su Windows

Questi passaggi vanno fatti **su Windows** (non in WSL), perché ATK HUB gira
lì e la cattura USB nativa (USBPcap) deve girare sullo stesso lato dove è
collegato fisicamente il dispositivo.

## 1. Trovare VID/PID della tastiera

- Apri **Gestione dispositivi** (Device Manager) → "Dispositivi HID" (Human
  Interface Devices) oppure "Controller USB".
- Cerca una voce plausibile (es. "USB Input Device", "HID-compliant vendor
  defined device", o col nome ATK/Yogo).
- Tasto destro → Proprietà → tab **Dettagli** → proprietà **ID hardware**.
  Riporta qualcosa tipo `HID\VID_XXXX&PID_YYYY&...`. Annotami VID e PID.

In alternativa, se hai Python su Windows, da PowerShell:
```
pip install pyusb
python -c "import usb.core; [print(d) for d in usb.core.find(find_all=True)]"
```

## 2. Installare Wireshark + USBPcap

- Scarica Wireshark per Windows (installer ufficiale) e durante
  l'installazione assicurati di flaggare **USBPcap**.
- Se Wireshark è già installato senza USBPcap, rilancia l'installer e
  aggiungilo, oppure scarica USBPcap standalone.

## 3. Catturare il traffico

1. Apri Wireshark come amministratore.
2. Nella lista delle interfacce dovresti vedere una o più voci
   `USBPcapN` (es. `USBPcap1`). Se hai più hub USB, potrebbe servire
   provare quella giusta (spesso quella dove risulta collegata la tastiera).
3. Avvia la cattura su quell'interfaccia PRIMA di aprire ATK HUB (o comunque
   prima di effettuare l'azione da catturare).
4. In ATK HUB:
   - Apri la sezione dello schermino pixel.
   - Cambia l'animazione selezionata (da una all'altra) — cattura #1.
   - Se possibile, prova a caricare/modificare qualcosa di custom anche se
     limitato (es. cambia un colore, un'icona) — cattura #2.
5. Ferma la cattura in Wireshark.
6. Filtra per rendere il file più leggibile, ad es. nel campo filtro:
   `usb.transfer_type == 0x03` (interrupt transfer, tipico per HID)
   oppure lascia tutto se non sei sicuro.
7. Salva come `.pcapng`, per esempio:
   `C:\Users\<TUO-UTENTE>\Desktop\atk_capture_1.pcap`

## 4. Portare il file in WSL

Da WSL il disco C: di Windows è visibile sotto `/mnt/c/...`. Quindi ad
esempio:
```
cp /mnt/c/Users/<TUO-UTENTE>/Desktop/atk_capture_1.pcap <percorso-del-repo>/captures/
```

Fammi sapere quando hai il file lì (o dimmi solo il percorso) e lo analizzo
da qui con tshark.

## Note utili per catture più pulite

- Fai catture brevi e mirate: entra in Wireshark, fai *una sola azione*
  (es. seleziona animazione B), fermati subito. Più la cattura è "chirurgica"
  più è facile isolare il comando giusto.
- Se puoi, ripeti la stessa identica azione 2 volte in catture separate:
  aiuta a distinguere i byte "fissi" (protocollo) da quelli che cambiano
  (dati/contatori/checksum).
- Segnati a parola quale azione hai fatto in quale cattura (es.
  `atk_capture_switch_anim1_to_anim2.pcap`).
