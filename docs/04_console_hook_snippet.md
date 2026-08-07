# Intercepting ATK HUB via chrome://inspect (Windows) + a console snippet

F12 does not open DevTools inside ATK HUB, so use real Chrome on Windows to
attach to the remote debugging process started earlier (port 9222). From the
same Windows machine this works with no networking issues — the blocker was
only between WSL and Windows.

## 1. Open chrome://inspect

- Open **Google Chrome** on Windows (ATK HUB must stay open, running with
  `--remote-debugging-port=9222`)
- Go to: `chrome://inspect/#devices`
- Under "Remote Target" you should see one or more ATK HUB pages/windows
  listed (with a URL like `https://hub.atk.pro/...` or `file://.../index.html`)
- Click **"inspect"** under the main entry (the one titled like the app's
  main window, not a secondary popup)

A real DevTools window opens, attached to ATK HUB's renderer.

## 2. Go to the Console tab

## 3. Paste this snippet and press Enter

```js
(() => {
  const { ipcRenderer } = window.require('electron');
  if (ipcRenderer.__atkHooked) { console.log('already hooked'); return; }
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

  console.log('%cATK HUB IPC hook installed.', 'color: white; background: green; padding: 2px 6px;');
})();
```

A green "ATK HUB IPC hook installed." message should appear immediately. An
error like `window.require is not a function` means that particular window
does not have `nodeIntegration` enabled — attach to a different
window/target from the chrome://inspect list.

## 4. Use the app normally

With the console still open:
1. Go to ATK HUB's dot-matrix screen section
2. Switch animation (from one preset to another)
3. If possible, change a colour or a custom parameter

Each action should produce `[IPC->]` / `[IPC<-]` lines in the console.

## 5. Collect the output

- Right click in the console → "Save as..." to save the whole log, **or**
- Select the relevant lines and copy them out

`scripts/parse_ipc_log.py` parses that pasted output. The interesting lines
are the ones whose channel names contain words like `hid`, `screen`, `lcd`,
`dot`, `image`, `pic`, `write`, `send` — but the parser copes with the whole
log, so there is no need to filter by hand.
