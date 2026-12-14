/* Shared top navigation shell for OOPS Mission Control V5 clickable mockups.
 * Call window.renderOOPSShell('overview' | 'control' | 'studio' | 'flights') inside a page.
 */
(function () {
  const NAV_ITEMS = [
    { id: "overview", label: "Overview", href: "./index.html" },
    { id: "control", label: "Mission Control", href: "./control.html", badge: true },
    { id: "studio", label: "Craft Studio", href: "./studio.html" },
    { id: "flights", label: "Flight Replay", href: "./flights.html" },
  ];

  window.renderOOPSShell = function renderOOPSShell(activeId, opts) {
    const mount = document.getElementById("oops-topbar");
    if (!mount) return;
    const options = opts || {};
    const vesselText = options.vessel || "Phoebe 2 · Minmus Orbit";
    const showHandoverPill = options.showHandoverPill !== false;

    const navHtml = NAV_ITEMS.map((item) => {
      const isActive = item.id === activeId;
      const dot = item.badge ? `<span class="nav-dot" title="1 run awaiting handover"></span>` : "";
      return `<a class="nav-link ${isActive ? "active" : ""}" href="${item.href}">${item.label}${dot}</a>`;
    }).join("");

    const handoverHtml = showHandoverPill
      ? `<a class="status-pill handover" href="./control.html" title="Jump to Mission Control handover">
           <span class="dot dot-warn"></span>
           <span><strong>2 Runs</strong> · 1 Handover</span>
         </a>`
      : "";

    mount.innerHTML = `
      <header class="topbar">
        <div class="topbar-left">
          <a class="brand" href="./index.html">
            <span class="brand-mark">O</span>
            <span>OOPS</span>
            <span class="brand-version">V5</span>
          </a>
          <nav class="primary-nav" aria-label="Primary">
            ${navHtml}
          </nav>
        </div>
        <div class="topbar-right">
          ${handoverHtml}
          <div class="status-pill" title="kRPC Broker · 127.0.0.1:8765">
            <span class="dot dot-go"></span>
            <span class="mono" style="font-size:12px;">KSP Live</span>
            <span style="color:var(--border);">|</span>
            <span style="color:var(--muted-foreground);">${vesselText}</span>
          </div>
        </div>
      </header>
    `;
  };
})();
