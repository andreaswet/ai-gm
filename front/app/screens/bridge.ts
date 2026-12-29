/** What the page can ask the app itself for (../preload.cjs). */
interface Bridge {
  /** The address of the server the player chose. */
  server(): Promise<string | null>;
  /** Chooses the server in a typed address or an invitation link: null, or what is wrong. */
  connect(text: string): Promise<string | null>;
  /** Signs this computer out without asking the server. */
  forget(): Promise<void>;
}

declare global {
  interface Window {
    aigm: Bridge;
  }
}

export const bridge = window.aigm;
