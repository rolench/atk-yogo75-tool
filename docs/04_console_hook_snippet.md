# Intercettare ATK HUB via chrome://inspect (Windows) + snippet console

Dato che F12 non apre le DevTools dentro ATK HUB, usiamo Chrome vero su
Windows per collegarci al processo di debug remoto che hai già avviato
(porta 9222) — dalla stessa macchina Windows funziona senza problemi di rete
(il blocco era solo tra WSL e Windows).

## 1. Apri chrome://inspect

- Apri **Google Chrome** su Windows (non serve chiuderlo/riaprire nulla
  di ATK HUB, deve restare aperto con `--remote-debugging-port=9222`)
- Vai all'indirizzo: `chrome://inspect/#devices`
- Dovresti vedere, sotto "Remote Target", una o più pagine/finestre di
  ATK HUB elencate (con URL tipo `https://hub.atk.pro/...` o simile,
  oppure `file://.../index.html`)
- Clicca **"inspect"** sotto la voce principale (probabilmente quella con
  il titolo della finestra principale dell'app, non popup secondari)

Si apre una finestra DevTools "vera" collegata al renderer di ATK HUB.

## 2. Vai nella tab Console

## 3. Incolla questo snippet e premi Invio

```js
(() => {
  const { ipcRenderer } = window.require('electron');
  if (ipcRenderer.__atkHooked) { console.log('già agganciato'); return; }
  ipcRenderer.__atkHooked = true;

  const origInvoke = ipcRenderer.invoke.bind(ipcRenderer);
  ipcRenderer.invoke = function (channel, ...args) {
    const ts = new Date().toISOString().slice(11, 23);
    console.log(`%c[IPC->] ${ts} ${channel}`, 'color: orange; font-weight: bold', args);
    return origInvoke(channel, ...args).then(
      (result) => {
        console.log(`%c[IPC<-] ${ts} ${channel}`, 'color: lightgreen', result);
        return result;
      },
      (err) => {
        console.log(`%c[IPC ERR] ${ts} ${channel}`, 'color: red', err);
        throw err;
      }
    );
  };

  const origSend = ipcRenderer.send.bind(ipcRenderer);
  ipcRenderer.send = function (channel, ...args) {
    console.log('%c[IPC SEND]', 'color: yellow', channel, args);
    return origSend(channel, ...args);
  };

  const origOn = ipcRenderer.on.bind(ipcRenderer);
  ipcRenderer.on = function (channel, listener) {
    console.log('%c[IPC ON registered]', 'color: cyan', channel);
    return origOn(channel, (event, ...a) => {
      console.log('%c[IPC EVENT]', 'color: violet', channel, a);
      return listener(event, ...a);
    });
  };

  console.log('%cATK HUB IPC hook installato.', 'color: white; background: green; padding: 2px 6px;');
})();
```

Dovresti vedere subito in console un messaggio verde "ATK HUB IPC hook
installato." Se invece vedi un errore tipo `window.require is not a
function`, dimmelo subito (vuol dire che questa finestra specifica non ha
`nodeIntegration` abilitato e serve agganciarsi a un'altra finestra/target
dalla lista di chrome://inspect).

## 4. Usa l'app normalmente

Con la console ancora aperta:
1. Vai nella sezione schermino pixel di ATK HUB
2. Cambia animazione (da una preimpostata a un'altra)
3. Se possibile, prova a modificare un colore o un parametro custom

Ogni azione dovrebbe generare righe `[IPC->]` / `[IPC<-]` in console.

## 5. Copiami l'output

- Tasto destro nella console → "Save as..." per salvare tutto il log, **oppure**
- Seleziona le righe rilevanti e incollamele direttamente in chat

Mi servono soprattutto le righe con nomi di canale che contengono parole
tipo `hid`, `screen`, `lcd`, `dot`, `image`, `pic`, `write`, `send` — ma
mandami pure tutto, filtro io.
