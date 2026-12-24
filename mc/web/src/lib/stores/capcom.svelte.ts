import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { WebLinksAddon } from "@xterm/addon-web-links";
import "@xterm/xterm/css/xterm.css";

export type McPaneMode = "logs" | "capcom" | "split" | "photos";

export interface TerminalStatusPayload {
  alive: boolean;
  pid: number | null;
  shell: string;
  cols: number;
  rows: number;
  exit_code: number | null;
}

const DRAWER_OPEN_KEY = "oops.capcom.drawerOpen.v1";
const DRAWER_WIDTH_KEY = "oops.capcom.drawerWidth.v1";
const MC_PANE_MODE_KEY = "oops.capcom.mcPaneMode.v1";

export const DRAWER_MIN_WIDTH = 360;
export const DRAWER_MAX_WIDTH = 960;
const DRAWER_DEFAULT_WIDTH = 540;

const INITIAL_BACKOFF_MS = 600;
const MAX_BACKOFF_MS = 8_000;

function readStoredBool(key: string, fallback: boolean): boolean {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = window.localStorage.getItem(key);
    if (raw === "true") return true;
    if (raw === "false") return false;
  } catch {
    // Ignore storage access errors
  }
  return fallback;
}

function readStoredNumber(key: string, fallback: number, min: number, max: number): number {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = window.localStorage.getItem(key);
    if (raw !== null) {
      const parsed = Number(raw);
      if (Number.isFinite(parsed)) {
        return Math.round(Math.max(min, Math.min(max, parsed)));
      }
    }
  } catch {
    // Ignore storage access errors
  }
  return fallback;
}

function readStoredPaneMode(key: string, fallback: McPaneMode): McPaneMode {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = window.localStorage.getItem(key);
    if (raw === "logs" || raw === "capcom" || raw === "split" || raw === "photos") {
      return raw;
    }
  } catch {
    // Ignore storage access errors
  }
  return fallback;
}

function writeStorage(key: string, value: string): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Ignore storage quota/privacy errors
  }
}

function wsUrl(path: string): string {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}${path}`;
}

class CapComTerminalStore {
  connected = $state<boolean>(false);
  alive = $state<boolean>(false);
  pid = $state<number | null>(null);
  shell = $state<string>("/usr/bin/zsh");
  cols = $state<number>(120);
  rows = $state<number>(32);
  exitCode = $state<number | null>(null);
  attached = $state<boolean>(false);

  drawerOpen = $state<boolean>(readStoredBool(DRAWER_OPEN_KEY, false));
  drawerWidth = $state<number>(
    readStoredNumber(DRAWER_WIDTH_KEY, DRAWER_DEFAULT_WIDTH, DRAWER_MIN_WIDTH, DRAWER_MAX_WIDTH),
  );
  mcPaneMode = $state<McPaneMode>(readStoredPaneMode(MC_PANE_MODE_KEY, "logs"));
  revealSeq = $state<number>(0);

  shellName = $derived.by(() => {
    const parts = this.shell.split("/");
    return parts[parts.length - 1] || "zsh";
  });

  private hostEl: HTMLDivElement | null = null;
  private activeSlot: HTMLElement | null = null;
  private resizeObserver: ResizeObserver | null = null;
  private fitRaf: number | null = null;

  private term: Terminal | null = null;
  private fitAddon: FitAddon | null = null;

  private ws: WebSocket | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private backoffMs = INITIAL_BACKOFF_MS;
  private wantConnected = false;
  private hasReceivedOutput = false;
  private lastSentCols = 0;
  private lastSentRows = 0;

  attach(slotEl: HTMLElement): void {
    if (typeof window === "undefined") return;

    if (this.resizeObserver) {
      this.resizeObserver.disconnect();
      this.resizeObserver = null;
    }

    if (!this.hostEl) {
      const el = document.createElement("div");
      el.className = "capcom-xterm-host h-full w-full overflow-hidden";
      el.dataset.capcomTerminal = "1";
      this.hostEl = el;
    }

    if (this.hostEl.parentElement !== slotEl) {
      slotEl.appendChild(this.hostEl);
    }

    this.activeSlot = slotEl;
    this.attached = true;

    this.ensureTerminalOpened();
    this.ensureConnected();

    this.resizeObserver = new ResizeObserver(() => {
      this.scheduleFit();
    });
    this.resizeObserver.observe(slotEl);
    this.scheduleFit();
  }

  detach(slotEl: HTMLElement): void {
    if (this.activeSlot !== slotEl) return;
    if (this.resizeObserver) {
      this.resizeObserver.disconnect();
      this.resizeObserver = null;
    }
    if (this.fitRaf !== null) {
      cancelAnimationFrame(this.fitRaf);
      this.fitRaf = null;
    }
    if (this.hostEl && this.hostEl.parentElement === slotEl) {
      slotEl.removeChild(this.hostEl);
    }
    this.activeSlot = null;
    this.attached = false;
  }

  setDrawerOpen(open: boolean): void {
    this.drawerOpen = open;
    writeStorage(DRAWER_OPEN_KEY, open ? "true" : "false");
    if (open) {
      requestAnimationFrame(() => {
        this.scheduleFit();
        this.focus();
      });
    }
  }

  toggleDrawer(): void {
    this.setDrawerOpen(!this.drawerOpen);
  }

  setDrawerWidth(widthPx: number): void {
    const clamped = Math.round(Math.max(DRAWER_MIN_WIDTH, Math.min(DRAWER_MAX_WIDTH, widthPx)));
    if (clamped === this.drawerWidth) return;
    this.drawerWidth = clamped;
    writeStorage(DRAWER_WIDTH_KEY, String(clamped));
  }

  setMcPaneMode(mode: McPaneMode): void {
    this.mcPaneMode = mode;
    writeStorage(MC_PANE_MODE_KEY, mode);
    if (mode === "capcom" || mode === "split") {
      requestAnimationFrame(() => {
        this.scheduleFit();
      });
    }
  }

  toggleForRoute(pathname: string): void {
    if (pathname === "/") {
      if (this.mcPaneMode === "logs" || this.mcPaneMode === "photos") {
        this.setMcPaneMode("split");
        this.revealSeq += 1;
        requestAnimationFrame(() => this.focus());
      } else {
        this.setMcPaneMode("logs");
      }
      return;
    }
    this.toggleDrawer();
  }

  sendInput(data: string): void {
    if (!data) return;
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "input", data }));
    }
  }

  launchAgy(): void {
    this.ensureConnected();
    this.sendInput("agy\r");
    this.focus();
  }

  clear(): void {
    this.term?.clear();
    this.focus();
  }

  async restart(): Promise<void> {
    this.hasReceivedOutput = false;
    this.term?.reset();
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "restart" }));
      this.lastSentCols = 0;
      this.lastSentRows = 0;
      this.scheduleFit();
      this.focus();
      return;
    }
    try {
      const res = await fetch("/api/terminal/restart", { method: "POST" });
      if (res.ok) {
        const st = (await res.json()) as Partial<TerminalStatusPayload>;
        this.applyStatus(st);
      }
    } catch {
      // Non-fatal; reconnect loop will re-establish session
    }
    this.ensureConnected();
    this.focus();
  }

  focus(): void {
    this.term?.focus();
  }

  private ensureTerminalOpened(): void {
    if (this.term || !this.hostEl) return;

    const term = new Terminal({
      cursorBlink: true,
      cursorStyle: "block",
      fontFamily:
        '"JetBrains Mono", "Fira Code", ui-monospace, SFMono-Regular, Menlo, monospace',
      fontSize: 13,
      lineHeight: 1.28,
      letterSpacing: 0,
      scrollback: 5000,
      convertEol: false,
      theme: {
        background: "#09090b",
        foreground: "#f4f4f5",
        cursor: "#fafafa",
        cursorAccent: "#09090b",
        selectionBackground: "rgba(250, 250, 250, 0.22)",
        selectionForeground: "#fafafa",
        black: "#18181b",
        red: "#f87171",
        green: "#4ade80",
        yellow: "#fbbf24",
        blue: "#60a5fa",
        magenta: "#c084fc",
        cyan: "#22d3ee",
        white: "#e4e4e7",
        brightBlack: "#52525b",
        brightRed: "#fca5a5",
        brightGreen: "#86efac",
        brightYellow: "#fde047",
        brightBlue: "#93c5fd",
        brightMagenta: "#d8b4fe",
        brightCyan: "#67e8f9",
        brightWhite: "#fafafa",
      },
    });

    const fitAddon = new FitAddon();
    const webLinksAddon = new WebLinksAddon();
    term.loadAddon(fitAddon);
    term.loadAddon(webLinksAddon);

    term.attachCustomKeyEventHandler((ev: KeyboardEvent) => {
      // Let Ctrl+` bubble to global CapCom toggle
      if (ev.ctrlKey && !ev.altKey && !ev.metaKey && (ev.code === "Backquote" || ev.key === "`")) {
        return false;
      }
      // Ctrl+Shift+C copies active selection instead of sending SIGINT
      if (
        ev.type === "keydown" &&
        ev.ctrlKey &&
        ev.shiftKey &&
        !ev.altKey &&
        !ev.metaKey &&
        ev.key.toLowerCase() === "c" &&
        term.hasSelection()
      ) {
        const text = term.getSelection();
        if (text && navigator.clipboard) {
          void navigator.clipboard.writeText(text);
        }
        return false;
      }
      // Let Ctrl+Shift+V trigger native browser paste into xterm
      if (
        ev.type === "keydown" &&
        ev.ctrlKey &&
        ev.shiftKey &&
        !ev.altKey &&
        !ev.metaKey &&
        ev.key.toLowerCase() === "v"
      ) {
        return false;
      }
      return true;
    });

    term.onData((data) => {
      this.sendInput(data);
    });

    term.open(this.hostEl);

    this.term = term;
    this.fitAddon = fitAddon;
  }

  private ensureConnected(): void {
    if (typeof window === "undefined") return;
    this.wantConnected = true;
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    this.openWs();
  }

  private openWs(): void {
    if (!this.wantConnected) return;
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }

    try {
      const ws = new WebSocket(wsUrl("/ws/terminal"));
      this.ws = ws;

      ws.onopen = () => {
        this.connected = true;
        this.backoffMs = INITIAL_BACKOFF_MS;
        this.lastSentCols = 0;
        this.lastSentRows = 0;
        this.scheduleFit();
      };

      ws.onmessage = (ev: MessageEvent) => {
        try {
          const msg = JSON.parse(String(ev.data)) as {
            type?: string;
            data?: string;
            replay?: boolean;
            alive?: boolean;
            pid?: number | null;
            shell?: string;
            cols?: number;
            rows?: number;
            exit_code?: number | null;
          };
          if (!msg || typeof msg !== "object") return;
          if (msg.type === "status") {
            this.applyStatus(msg);
          } else if (msg.type === "output" && typeof msg.data === "string") {
            if (msg.replay && this.hasReceivedOutput) {
              this.term?.reset();
            }
            this.hasReceivedOutput = true;
            this.term?.write(msg.data);
          }
        } catch {
          // Ignore malformed frame
        }
      };

      ws.onerror = () => {
        ws.close();
      };

      ws.onclose = () => {
        if (this.ws === ws) {
          this.ws = null;
        }
        this.connected = false;
        if (this.wantConnected) {
          const delay = this.backoffMs;
          this.backoffMs = Math.min(MAX_BACKOFF_MS, Math.round(this.backoffMs * 1.7));
          this.reconnectTimer = setTimeout(() => this.openWs(), delay);
        }
      };
    } catch {
      if (this.wantConnected) {
        const delay = this.backoffMs;
        this.backoffMs = Math.min(MAX_BACKOFF_MS, Math.round(this.backoffMs * 1.7));
        this.reconnectTimer = setTimeout(() => this.openWs(), delay);
      }
    }
  }

  private applyStatus(msg: Partial<TerminalStatusPayload>): void {
    if (typeof msg.alive === "boolean") this.alive = msg.alive;
    if (msg.pid === null || typeof msg.pid === "number") this.pid = msg.pid;
    if (typeof msg.shell === "string" && msg.shell) this.shell = msg.shell;
    if (typeof msg.cols === "number") this.cols = msg.cols;
    if (typeof msg.rows === "number") this.rows = msg.rows;
    if (msg.exit_code === null || typeof msg.exit_code === "number") {
      this.exitCode = msg.exit_code;
    }
  }

  private scheduleFit(): void {
    if (typeof window === "undefined") return;
    if (this.fitRaf !== null) {
      cancelAnimationFrame(this.fitRaf);
    }
    this.fitRaf = requestAnimationFrame(() => {
      this.fitRaf = null;
      this.fitAndSync();
    });
  }

  private fitAndSync(): void {
    if (!this.term || !this.fitAddon || !this.activeSlot) return;
    const rect = this.activeSlot.getBoundingClientRect();
    if (rect.width < 40 || rect.height < 40) return;

    try {
      this.fitAddon.fit();
    } catch {
      return;
    }

    const nextCols = this.term.cols;
    const nextRows = this.term.rows;
    if (nextCols < 20 || nextRows < 5) return;

    if (
      this.ws &&
      this.ws.readyState === WebSocket.OPEN &&
      (nextCols !== this.lastSentCols || nextRows !== this.lastSentRows)
    ) {
      this.lastSentCols = nextCols;
      this.lastSentRows = nextRows;
      this.ws.send(JSON.stringify({ type: "resize", cols: nextCols, rows: nextRows }));
    }
  }
}

export const capcomStore = new CapComTerminalStore();
