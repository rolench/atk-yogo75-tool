const { chromium } = require('playwright');

// Mock navigator.hid so the real ATK web app thinks a keyboard is connected.
// We log every sendReport/sendFeatureReport call (that's the actual USB
// protocol bytes the real firmware would receive).
const initScript = () => {
  class FakeHIDDevice extends EventTarget {
    constructor(vendorId, productId, usagePage, usage) {
      super();
      this.vendorId = vendorId;
      this.productId = productId;
      this.productName = 'ATK Yogo 75 Pro (mock)';
      this.opened = false;
      this.collections = [{
        usagePage, usage,
        inputReports: [{ reportId: 0, items: [] }],
        outputReports: [{ reportId: 0, items: [] }],
        featureReports: [{ reportId: 0, items: [] }],
      }];
    }
    async open() { this.opened = true; window.__log('DEVICE_OPEN', {}); }
    async close() { this.opened = false; }
    async sendReport(reportId, data) {
      const bytes = new Uint8Array(data.buffer || data);
      window.__log('sendReport', { reportId, hex: window.__toHex(bytes) });
    }
    async sendFeatureReport(reportId, data) {
      const bytes = new Uint8Array(data.buffer || data);
      window.__log('sendFeatureReport', { reportId, hex: window.__toHex(bytes) });
    }
    async receiveFeatureReport(reportId) {
      window.__log('receiveFeatureReport(request)', { reportId });
      // Return zeros; app logic may not like this but we log what it asked for.
      return new DataView(new ArrayBuffer(64));
    }
  }

  const devices = [];
  // Pretend a device was already authorized/paired previously, so getDevices()
  // returns it without needing a requestDevice() user-gesture flow.
  devices.push(new FakeHIDDevice(14139, 0x1000, 65376, 97));

  navigator.hid = {
    async requestDevice(options) {
      window.__log('requestDevice', { options: JSON.stringify(options) });
      const filters = (options && options.filters) || [];
      const made = filters.slice(0, 5).map(f => {
        const d = new FakeHIDDevice(f.vendorId, f.productId, f.usagePage, f.usage);
        devices.push(d);
        return d;
      });
      return made;
    },
    async getDevices() {
      window.__log('getDevices', { count: devices.length });
      return devices;
    },
    addEventListener(...args) { window.__log('hid.addEventListener', { type: args[0] }); },
    removeEventListener() {},
  };
};

(async () => {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage();

  page.on('console', msg => {
    console.log('[page console]', msg.type(), msg.text());
  });
  page.on('pageerror', err => {
    console.log('[page error]', err.message);
  });

  await page.exposeFunction('__log', (event, payload) => {
    console.log('[HID]', event, JSON.stringify(payload));
  });
  await page.exposeFunction('__toHex', (bytes) => {
    return Array.from(bytes).map(b => b.toString(16).padStart(2, '0')).join(' ');
  });

  await page.addInitScript(initScript);

  console.log('Navigating to https://hub.atk.pro/ ...');
  try {
    await page.goto('https://hub.atk.pro/', { waitUntil: 'load', timeout: 60000 });
  } catch (e) {
    console.log('goto error (continuing):', e.message);
  }
  await page.waitForTimeout(6000);

  console.log('Page loaded. Taking screenshot...');
  await page.screenshot({ path: 'screenshots/01_initial.png', fullPage: true });

  console.log('Dumping visible text/buttons for exploration...');
  const buttons = await page.$$eval('button, [role=button], a', els =>
    els.slice(0, 100).map(e => ({ tag: e.tagName, text: (e.textContent || '').trim().slice(0, 60), cls: e.className }))
  );
  console.log(JSON.stringify(buttons, null, 2));

  console.log('Clicking Add Device...');
  const addBtn = await page.$('button:has-text("Add Device")');
  if (addBtn) {
    await addBtn.click();
    await page.waitForTimeout(3000);
    await page.screenshot({ path: 'screenshots/02_after_add_device.png', fullPage: true });
    const bodyText = await page.evaluate(() => document.body.innerText);
    console.log('--- BODY TEXT after Add Device ---');
    console.log(bodyText.slice(0, 3000));
  } else {
    console.log('Add Device button not found');
  }

  await page.waitForTimeout(2000);
  await browser.close();
})();
