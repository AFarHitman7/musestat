import type { CompareResult, Meta } from "../types";
import { compareTaste } from "../api";
import { compareStatic } from "../staticCompare";
import { n } from "../format";
import { esc } from "../ui";

export function renderCompare(meta: Meta, range: string, source: string): { html: string; bind: (root: HTMLElement) => void } {
  const rangeOptions = meta.static
    ? `<option value="all" selected>All time (public)</option>`
    : meta.ranges
        .map((r) => `<option value="${esc(r.key)}" ${r.key === range ? "selected" : ""}>${esc(r.label)}</option>`)
        .join("");

  return {
    html: `
    <div class="page-tools">
      <div>
        <span class="label">Compare</span>
        <div class="counts">Playlist coverage and public profile overlap. ${meta.static ? "All-time public snapshot." : "Selected range."}</div>
      </div>
    </div>

    <section class="compare-grid">
      <div class="sheet" style="display:flex;flex-direction:column;gap:12px">
        <div class="section-bar">
          <div><span class="label">Input</span><h2>Playlist or profile</h2></div>
        </div>
        <div class="segmented" role="tablist" aria-label="Compare source">
          <button type="button" class="segment is-active" data-mode="text" role="tab" aria-selected="true">Track list</button>
          <button type="button" class="segment" data-mode="url" role="tab" aria-selected="false">Public link</button>
        </div>
        <div id="compare-fields">
          <label class="field" id="field-text">
            <span>Paste tracks</span>
            <textarea id="compare-value" rows="8" placeholder="Artist - Track&#10;Frank Sinatra - Fly Me to the Moon&#10;Mac DeMarco - Chamber of Reflection"></textarea>
            <small>One track per line. CSV with artist and title columns also works.</small>
          </label>
          <label class="field" id="field-url" hidden>
            <span>Playlist or profile URL</span>
            <input id="compare-url" type="url" placeholder="https://listenbrainz.org/playlist/… or https://listenbrainz.org/user/…" />
            <small>ListenBrainz playlists and profiles. Last.fm needs an API key and the private dashboard. Spotify needs an export.</small>
          </label>
        </div>
        <div class="form-row">
          <label class="field field-inline">
            <span>Compare against</span>
            <select id="compare-range" ${meta.static ? "disabled" : ""}>${rangeOptions}</select>
          </label>
          <button class="button" id="compare-run" type="button">Find match</button>
        </div>
        <p class="compare-error" id="compare-error" role="alert"></p>
      </div>

      <aside class="sheet compare-aside">
        <div class="section-bar">
          <div><span class="label">Method</span><h2>How the number works</h2></div>
        </div>
        <p><strong>Playlist</strong> — the share of recognizable tracks you have played. Lines that cannot be matched are not counted.</p>
        <p><strong>Profile</strong> — your top 50 artists against their public top 50. Add the smaller share of each shared artist.</p>
        <p class="mini-note">No account, no tracking.${meta.static ? " Public page: all-time plays only." : ""}</p>
      </aside>
    </section>

    <section id="compare-result" class="compare-result" aria-live="polite"></section>
    `,
    bind(root) {
      let mode: "text" | "url" = "text";
      const value = root.querySelector<HTMLTextAreaElement>("#compare-value");
      const url = root.querySelector<HTMLInputElement>("#compare-url");
      const rangeSelect = root.querySelector<HTMLSelectElement>("#compare-range");
      const error = root.querySelector<HTMLElement>("#compare-error");
      const result = root.querySelector<HTMLElement>("#compare-result");
      const run = root.querySelector<HTMLButtonElement>("#compare-run");
      const fieldText = root.querySelector<HTMLElement>("#field-text");
      const fieldUrl = root.querySelector<HTMLElement>("#field-url");

      root.querySelectorAll<HTMLButtonElement>(".segment").forEach((button) => {
        button.addEventListener("click", () => {
          mode = (button.dataset.mode as "text" | "url") ?? "text";
          root.querySelectorAll(".segment").forEach((b) => {
            b.classList.toggle("is-active", b === button);
            b.setAttribute("aria-selected", String(b === button));
          });
          if (fieldText && fieldUrl) {
            fieldText.hidden = mode !== "text";
            fieldUrl.hidden = mode !== "url";
          }
        });
      });

      run?.addEventListener("click", async () => {
        if (!error || !result || !run) return;
        error.textContent = "";
        const payloadValue = mode === "text" ? value?.value ?? "" : url?.value ?? "";
        if (!payloadValue.trim()) {
          error.textContent = mode === "text" ? "Paste at least one track." : "Paste a supported public link.";
          return;
        }
        run.disabled = true;
        run.textContent = "Reading…";
        result.innerHTML = `<div class="sheet loading">Comparing…</div>`;
        try {
          const data = meta.static
            ? await compareStatic({ mode, value: payloadValue })
            : await compareTaste({
                mode,
                value: payloadValue,
                range: rangeSelect?.value ?? "all",
                source,
              });
          result.innerHTML = renderResult(data);
        } catch (exc) {
          result.innerHTML = "";
          error.textContent = exc instanceof Error ? exc.message : String(exc);
        } finally {
          run.disabled = false;
          run.textContent = "Find match";
        }
      });
    },
  };
}

function renderResult(data: CompareResult): string {
  const isProfile = data.kind === "profile";
  const score = Math.max(0, Math.min(100, data.score));
  return `<div class="result-card">
    <div class="result-top">
      <div class="score-block">
        <strong class="score-value">${Math.round(score)}<span style="font-size:22px">%</span></strong>
        <span class="score-label">${isProfile ? "Artist overlap" : "Playlist coverage"}</span>
        <div class="score-bar"><i style="width:${score}%"></i></div>
      </div>
      <div class="result-copy">
        <p class="label">${isProfile ? "Profile match" : "Playlist overlap"}</p>
        <h2>${esc(data.label)}</h2>
        <p>${esc(data.explanation ?? "")}</p>
        ${data.provider ? `<p class="mini-note">${esc(data.provider === "listenbrainz" ? "ListenBrainz" : data.provider)}${data.profile ? ` / ${esc(data.profile)}` : ""}</p>` : ""}
      </div>
    </div>
    ${isProfile ? renderProfile(data) : renderPlaylist(data)}
  </div>`;
}

function renderPlaylist(data: CompareResult): string {
  const heard = (data.heard_tracks ?? [])
    .map((t) => `<li><span>${esc(t.title)}<small>${esc(t.artist)}</small></span><b>${n(t.plays)}</b></li>`)
    .join("");
  const unheard = (data.unheard ?? [])
    .map((t) => `<li><span>${esc(t.title)}<small>${esc(t.artist)}</small></span><b>0</b></li>`)
    .join("");
  const unmatched = (data.unmatched ?? [])
    .map((t) => `<li><span>${esc(t.title)}<small>${esc(t.artist || "artist unknown")}</small></span><b>?</b></li>`)
    .join("");
  return `<div class="result-grid">
    <div class="result-block">
      <h3>Heard <span>${n(data.heard ?? 0)}</span></h3>
      <ul class="result-list">${heard || `<li class="empty">No matched tracks.</li>`}</ul>
    </div>
    <div class="result-block">
      <h3>Not played <span>${n((data.matched ?? 0) - (data.heard ?? 0))}</span></h3>
      <ul class="result-list">${unheard || `<li class="empty">Every matched track has been played.</li>`}</ul>
      ${unmatched ? `<h3 style="margin-top:14px">Unidentified <span>${n(data.unmatched_count ?? 0)}</span></h3><ul class="result-list muted">${unmatched}</ul>` : ""}
    </div>
  </div>`;
}

function renderProfile(data: CompareResult): string {
  const shared = data.shared_artists ?? [];
  const sharedRows = shared
    .map((artist) => {
      if (typeof artist === "string") return `<li><span>${esc(artist)}</span></li>`;
      return `<li class="share-row">
        <span class="share-name">${esc(artist.name)}</span>
        <span class="share-bars"><i class="share-you" style="width:${artist.your_share}%"></i><i class="share-them" style="width:${artist.their_share}%"></i></span>
        <b>${artist.your_share}% / ${artist.their_share}%</b>
      </li>`;
    })
    .join("");
  const mine = (data.my_top ?? []).map((a) => `<li><span>${esc(a.name)}</span><b>${n(a.plays)}</b></li>`).join("");
  const theirs = (data.their_top ?? []).map((a) => `<li><span>${esc(a.name)}</span><b>${n(a.plays)}</b></li>`).join("");
  return `<div class="result-grid">
    <div class="result-block">
      <h3>Shared artists <span>${n(data.overlap_count ?? 0)}</span></h3>
      <ul class="result-list share-list">${sharedRows || `<li class="empty">No shared artists in either top 50.</li>`}</ul>
    </div>
    <div class="result-block">
      <div class="result-columns">
        <div><h3>You</h3><ul class="result-list">${mine}</ul></div>
        <div><h3>Them</h3><ul class="result-list">${theirs}</ul></div>
      </div>
    </div>
  </div>`;
}
