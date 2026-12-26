// The Alpha Vantage sign-up window stays on Alpha Vantage, uses its own
// session, refuses permissions and only reads a key from Alpha Vantage's page.
import { beforeEach, describe, expect, it, vi } from 'vitest';

const h = vi.hoisted(() => ({
  opts: undefined as any,
  on: new Map<string, (...a: any[]) => void>(),
  url: 'https://www.alphavantage.co/support/',
  text: '',
  executeJavaScript: vi.fn(),
  partitions: [] as string[],
  permReq: undefined as any,
  permCheck: undefined as any,
}));

vi.mock('electron', () => {
  class BrowserWindow {
    destroyed = false;
    webContents = {
      setWindowOpenHandler: vi.fn(),
      on: (e: string, l: (...a: any[]) => void) => { h.on.set(e, l); },
      getURL: () => h.url,
      executeJavaScript: (...a: unknown[]) => { h.executeJavaScript(...a); return Promise.resolve(h.text); },
    };
    constructor(opts: unknown) { h.opts = opts; }
    loadURL = vi.fn(() => Promise.resolve());
    on = vi.fn();
    isDestroyed() { return this.destroyed; }
    close() { this.destroyed = true; }
  }
  return {
    BrowserWindow,
    session: {
      fromPartition: (p: string) => {
        h.partitions.push(p);
        return {
          setPermissionRequestHandler: (f: unknown) => { h.permReq = f; },
          setPermissionCheckHandler: (f: unknown) => { h.permCheck = f; },
        };
      },
    },
  };
});

import { extractIssuedKey, isAlphaVantageUrl, openAlphaVantageSignup } from '../../electron/av-signup';

beforeEach(() => {
  h.on.clear();
  h.url = 'https://www.alphavantage.co/support/';
  h.text = '';
  h.executeJavaScript.mockClear();
  vi.useFakeTimers();
});

describe('isAlphaVantageUrl', () => {
  it('accepts https Alpha Vantage pages only', () => {
    expect(isAlphaVantageUrl('https://www.alphavantage.co/support/#api-key')).toBe(true);
    expect(isAlphaVantageUrl('https://alphavantage.co/')).toBe(true);
    for (const u of ['http://www.alphavantage.co/', 'https://alphavantage.co.evil.example/',
      'https://evil-alphavantage.co/', 'https://example.com/?alphavantage.co', 'file:///x', '', null]) {
      expect(isAlphaVantageUrl(u as string)).toBe(false);
    }
  });
});

describe('extractIssuedKey', () => {
  it('reads the labelled key only', () => {
    expect(extractIssuedKey('Welcome! Here is your API key: ABCD1234EFGH5678. Please')).toBe('ABCD1234EFGH5678');
    expect(extractIssuedKey('Get your free API key today')).toBeNull();
    expect(extractIssuedKey(42)).toBeNull();
  });
});

describe('openAlphaVantageSignup', () => {
  it('uses its own session, refuses permissions and blocks other sites', async () => {
    void openAlphaVantageSignup(null);
    expect(h.opts.webPreferences).toMatchObject({ partition: 'av-signup', sandbox: true, contextIsolation: true });
    expect(h.opts.webPreferences.preload).toBeUndefined();
    expect(h.partitions).toContain('av-signup');
    let granted: boolean | undefined;
    h.permReq(null, 'media', (ok: boolean) => { granted = ok; });
    expect(granted).toBe(false);
    expect(h.permCheck()).toBe(false);

    const nav = h.on.get('will-navigate')!;
    const bad = { preventDefault: vi.fn() };
    nav(bad, 'https://phish.example/login');
    expect(bad.preventDefault).toHaveBeenCalled();
    const good = { preventDefault: vi.fn() };
    nav(good, 'https://www.alphavantage.co/create_post/');
    expect(good.preventDefault).not.toHaveBeenCalled();

    const redirect = h.on.get('will-redirect')!;
    const r = { preventDefault: vi.fn(), url: 'https://phish.example/', isMainFrame: true };
    redirect(r);
    expect(r.preventDefault).toHaveBeenCalled();
    const sub = { preventDefault: vi.fn(), url: 'https://www.google.com/recaptcha/', isMainFrame: false };
    h.on.get('will-frame-navigate')!(sub);
    expect(sub.preventDefault).not.toHaveBeenCalled();
  });

  it('does not read a key while the window is on another site', async () => {
    const result = openAlphaVantageSignup(null);
    h.url = 'https://phish.example/';
    h.text = 'API key: ZZZZ1111YYYY2222';
    await vi.advanceTimersByTimeAsync(1000);
    expect(h.executeJavaScript).not.toHaveBeenCalled();
    h.url = 'https://www.alphavantage.co/support/';
    h.text = 'Here is your API key: ABCD1234EFGH5678.';
    await vi.advanceTimersByTimeAsync(400);
    await expect(result).resolves.toBe('ABCD1234EFGH5678');
  });
});
