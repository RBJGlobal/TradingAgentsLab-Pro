import { BrowserWindow, session } from 'electron';

/**
 * In-app Alpha Vantage free-key signup (defensive against funnelling our paying
 * users to the competitor promo Alpha Vantage shows below the issued key).
 *
 * We open Alpha Vantage's REAL key page in a fully isolated child window. The
 * user fills the real form themselves (no automation, no page modification), we
 * watch for the issued key, and the moment it appears we hand it back and close
 * the window BEFORE the user can scroll to the promo shown beneath it. If the
 * page ever changes and capture misses, the window simply stays open and the
 * user copies the key manually into Settings, so the flow degrades gracefully
 * rather than breaking.
 */

const AV_KEY_URL = 'https://www.alphavantage.co/support/#api-key';

// An in-memory session of its own: the external page shares no cookies,
// storage or cache with the app, and nothing is kept after the window closes.
const AV_PARTITION = 'av-signup';

/** The window may only show Alpha Vantage's own https pages. */
export function isAlphaVantageUrl(url: string | null | undefined): boolean {
  if (!url) return false;
  try {
    const u = new URL(url);
    const host = u.hostname.toLowerCase();
    return (
      u.protocol === 'https:' &&
      (host === 'alphavantage.co' || host.endsWith('.alphavantage.co'))
    );
  } catch {
    return false;
  }
}

/** Pull the issued key out of the result page text, if it is there. */
export function extractIssuedKey(text: unknown): string | null {
  if (typeof text !== 'string') return null;
  const m = text.match(KEY_IN_RESULT);
  return m && m[1] ? m[1].toUpperCase() : null;
}

// Alpha Vantage's confirmed result message: "Welcome to Alpha Vantage! Here is
// your API key: XXXXXXXXXXXXXXXX. Please record this API key at a safe place..."
// followed a few lines down by a competitor promo. We anchor on "API key:"
// then the token (16 uppercase-alphanumeric chars; range allows for drift).
// That labelled-token pattern does not exist before the form is submitted, so
// there are no false positives from the form/docs, and matching text (not exact
// HTML) survives minor markup changes.
const KEY_IN_RESULT = /API key:\s*([A-Z0-9]{12,24})/i;

// Poll fast so we capture-and-close within a few hundred ms of the key
// appearing, before the user can read down to the promo shown beneath it.
const POLL_MS = 350;

/**
 * Resolves with the captured key, or null if the user closed the window first.
 */
export function openAlphaVantageSignup(
  parent: BrowserWindow | null,
): Promise<string | null> {
  return new Promise((resolve) => {
    const child = new BrowserWindow({
      parent: parent ?? undefined,
      modal: false,
      width: 760,
      height: 800,
      title: 'Get an Alpha Vantage key',
      backgroundColor: '#0d1117',
      autoHideMenuBar: true,
      webPreferences: {
        // Hard isolation: the external page runs walled off and cannot reach
        // any of our app internals. No preload is injected into it.
        nodeIntegration: false,
        contextIsolation: true,
        sandbox: true,
        partition: AV_PARTITION,
        navigateOnDragDrop: false,
        webviewTag: false,
      },
    });

    // Keep the flow contained: deny any popups the external page tries to open.
    child.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));

    // There is no address bar, so the window must never show another site.
    const stayOnAlphaVantage = (event: { preventDefault: () => void }, url?: string) => {
      if (!isAlphaVantageUrl(url)) event.preventDefault();
    };
    const wcOn = child.webContents.on.bind(child.webContents) as unknown as (
      e: string,
      l: (...a: any[]) => void,
    ) => void;
    wcOn('will-navigate', (e: { preventDefault: () => void }, url: string) => stayOnAlphaVantage(e, url));
    // Main frame only: embedded frames (a CAPTCHA, for instance) may come from
    // other hosts, and the window still only ever shows Alpha Vantage.
    const mainFrameOnly = (e: { preventDefault: () => void; url: string; isMainFrame?: boolean }) => {
      if (e.isMainFrame !== false) stayOnAlphaVantage(e, e.url);
    };
    wcOn('will-redirect', mainFrameOnly);
    wcOn('will-frame-navigate', mainFrameOnly);
    wcOn('will-attach-webview', (e: { preventDefault: () => void }) => e.preventDefault());

    // No camera, location, notifications or anything else for the external page.
    const avSession = session.fromPartition(AV_PARTITION);
    avSession.setPermissionRequestHandler((_wc, _perm, cb) => cb(false));
    avSession.setPermissionCheckHandler(() => false);

    let settled = false;
    let timer: ReturnType<typeof setInterval> | null = null;

    const finish = (key: string | null) => {
      if (settled) return;
      settled = true;
      if (timer) clearInterval(timer);
      if (!child.isDestroyed()) child.close();
      resolve(key);
    };

    void child.loadURL(AV_KEY_URL);

    // Poll the page text for the issued key. Reading via executeJavaScript from
    // the main process keeps the external page passive (read-only, no injected
    // bridge). We only ever read innerText, never write.
    timer = setInterval(() => {
      if (child.isDestroyed()) {
        finish(null);
        return;
      }
      // Only trust text on Alpha Vantage's own page.
      if (!isAlphaVantageUrl(child.webContents.getURL())) return;
      child.webContents
        .executeJavaScript(
          'document.documentElement ? document.documentElement.innerText : ""',
        )
        .then((text: unknown) => {
          const key = extractIssuedKey(text);
          if (key) finish(key);
        })
        .catch(() => {
          /* page navigating / not ready yet — keep polling */
        });
    }, POLL_MS);

    child.on('closed', () => finish(null));
  });
}
