export function esc(value: unknown): string {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

export function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  attrs: Record<string, string> = {},
  html?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (html !== undefined) node.innerHTML = html;
  return node;
}

export function sourceDot(id: string, label?: string, color = "#96968f"): string {
  return `<span class="dot" data-source="${esc(id)}" style="background:${esc(color)}" aria-hidden="true"></span>${label ? `<span class="dot-label">${esc(label)}</span>` : ""}`;
}

export function sourceName(id: string): string {
  return id;
}

export function sectionHead(eyebrow: string, title: string, subtitle = ""): string {
  return `<div class="section-head">
    <p class="eyebrow">${esc(eyebrow)}</p>
    <h2>${esc(title)}</h2>
    ${subtitle ? `<p class="section-sub">${esc(subtitle)}</p>` : ""}
  </div>`;
}

export function statTile(label: string, value: string, note = "", tone = ""): string {
  return `<div class="stat ${tone ? `stat-${tone}` : ""}">
    <span class="stat-label">${esc(label)}</span>
    <strong class="stat-value">${value}</strong>
    ${note ? `<span class="stat-note">${note}</span>` : ""}
  </div>`;
}

export function empty(message: string): string {
  return `<div class="empty"><p>${esc(message)}</p></div>`;
}

export function until(iso: string | null | undefined): string {
  if (!iso) return "not synced yet";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "not synced yet";
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(d);
}
