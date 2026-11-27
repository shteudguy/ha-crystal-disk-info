function escapeHtml(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

class CrystalDiskCard extends HTMLElement {
  setConfig(config) {
    if (!config || !config.entity) {
      throw new Error("Укажите entity (sensor.*_tekhsostoianie)");
    }
    this._config = config;
    this._selectedEntity = config.entity;
    this._lastSig = null;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 8;
  }

  static getConfigElement() {
    return document.createElement("crystal-disk-card-editor");
  }

  static getStubConfig(hass) {
    const found = Object.keys(hass?.states || {}).find(
      (id) => id.startsWith("sensor.") && Array.isArray(hass.states[id]?.attributes?.smart_attributes)
    );
    return { entity: found || "sensor.disk_health" };
  }

  _discoverDiskEntities() {
    if (!this._hass?.states) return [];
    return Object.keys(this._hass.states)
      .filter((id) => id.startsWith("sensor.") && Array.isArray(this._hass.states[id]?.attributes?.smart_attributes))
      .sort();
  }

  async _handleRefresh() {
    if (!this._hass || this._refreshing) return;
    this._refreshing = true;
    this._lastSig = null;
    this._render();
    try {
      await this._hass.callService("crystal_disk_info", "refresh", {});
    } catch (_err) {
      await this._hass.callService("homeassistant", "update_entity", {
        entity_id: this._selectedEntity || this._config.entity,
      });
    } finally {
      this._refreshing = false;
      this._lastSig = null;
      this._render();
    }
  }

  _render() {
    if (!this._hass || !this._config) return;
    const targetEntity = this._selectedEntity || this._config.entity;
    const stateObj = this._hass.states[targetEntity] || this._hass.states[this._config.entity];
    const allDisks = this._discoverDiskEntities();

    const sig = JSON.stringify([
      targetEntity,
      stateObj?.state,
      stateObj?.last_updated,
      allDisks,
      Boolean(this._refreshing),
    ]);
    if (sig === this._lastSig) return;
    this._lastSig = sig;

    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
    }
    if (!stateObj) {
      this.shadowRoot.innerHTML = `<ha-card style="padding:16px">Entity <b>${escapeHtml(targetEntity)}</b> не найдена</ha-card>`;
      return;
    }

    const a = stateObj.attributes || {};
    const code = a.health_code || "good";
    const healthColor =
      code === "bad" ? "#e53935" : code === "caution" ? "#fb8c00" : "#2e7d32";
    const healthBg =
      code === "bad"
        ? "rgba(229,57,53,0.14)"
        : code === "caution"
        ? "rgba(251,140,0,0.14)"
        : "rgba(46,125,50,0.14)";

    const temp = a.temperature_c;
    const hasTemp = typeof temp === "number" && Number.isFinite(temp);
    const tempColor = hasTemp
      ? temp >= 70
        ? "#e53935"
        : temp >= 55
        ? "#fb8c00"
        : "#1976d2"
      : "#607d8b";
    const tempBg = hasTemp
      ? temp >= 70
        ? "rgba(229,57,53,0.14)"
        : temp >= 55
        ? "rgba(251,140,0,0.14)"
        : "rgba(25,118,210,0.14)"
      : "rgba(96,125,139,0.14)";

    const healthPct =
      typeof a.health_percent === "number" && Number.isFinite(a.health_percent)
        ? Math.max(0, Math.min(100, a.health_percent))
        : null;
    const attrs = Array.isArray(a.smart_attributes) ? a.smart_attributes : [];
    const rowsHtml = attrs
      .map((row) => {
        const dotColor =
          row.status === "crit" ? "#e53935" : row.status === "warn" ? "#fb8c00" : "#43a047";
        return `
          <tr>
            <td class="dot-col"><span class="dot" style="background:${dotColor}"></span></td>
            <td class="id-col">${escapeHtml(row.id ?? "")}</td>
            <td class="name-col">${escapeHtml(row.name ?? "")}</td>
            <td class="val-col">${escapeHtml(row.value ?? "")}</td>
          </tr>`;
      })
      .join("");

    const tabsHtml =
      allDisks.length > 1
        ? `<div class="disk-tabs">${allDisks
            .map((eid) => {
              const st = this._hass.states[eid];
              const lbl = st?.attributes?.model || eid;
              const active = eid === stateObj.entity_id ? "active" : "";
              return `<button type="button" class="disk-tab ${active}" data-eid="${escapeHtml(eid)}">${escapeHtml(lbl)}</button>`;
            })
            .join("")}</div>`
        : "";

    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; }
        ha-card { padding: 16px; color: var(--primary-text-color); font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif); }
        .disk-tabs { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
        .disk-tab { border: 1px solid var(--divider-color, rgba(127,127,127,0.28)); background: transparent; color: var(--primary-text-color); border-radius: 8px; padding: 4px 10px; font-size: 12px; cursor: pointer; }
        .disk-tab.active { background: var(--primary-color, #03a9f4); color: #fff; border-color: transparent; font-weight: 600; }
        .top-title { display: flex; justify-content: space-between; align-items: center; gap: 10px; border-bottom: 1px solid var(--divider-color, rgba(127,127,127,0.2)); padding-bottom: 10px; margin-bottom: 14px; }
        .title-left { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
        .model { font-size: 16px; font-weight: 700; letter-spacing: 0.2px; overflow: hidden; text-overflow: ellipsis; }
        .cap { font-size: 12.5px; color: var(--secondary-text-color); font-weight: 500; }
        .refresh-btn { border: 1px solid var(--divider-color, rgba(127,127,127,0.28)); background: var(--secondary-background-color, rgba(127,127,127,0.08)); color: var(--primary-text-color); border-radius: 8px; padding: 6px 10px; font-size: 12px; font-weight: 600; cursor: pointer; white-space: nowrap; }
        .refresh-btn:hover { opacity: 0.85; }
        .refresh-btn:disabled { opacity: 0.55; cursor: wait; }
        .summary-grid { display: grid; grid-template-columns: 132px 1fr; gap: 14px; margin-bottom: 16px; }
        @media (max-width: 560px) { .summary-grid { grid-template-columns: 1fr; } }
        .left-boxes { display: flex; flex-direction: column; gap: 10px; }
        .kpi-box { border-radius: 10px; padding: 10px; text-align: center; border: 1px solid var(--divider-color, rgba(127,127,127,0.2)); }
        .kpi-label { font-size: 11px; text-transform: uppercase; opacity: 0.8; margin-bottom: 4px; }
        .kpi-main { font-size: 18px; font-weight: 700; line-height: 1.2; }
        .kpi-sub { font-size: 13px; font-weight: 600; margin-top: 2px; }
        .life-bar { margin-top: 6px; height: 5px; border-radius: 999px; background: rgba(127,127,127,0.22); overflow: hidden; }
        .life-fill { height: 100%; border-radius: 999px; }
        .info-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 6px 14px; font-size: 12.5px; align-content: start; }
        @media (max-width: 480px) { .info-grid { grid-template-columns: 1fr; } }
        .kv { display: flex; justify-content: space-between; gap: 8px; border-bottom: 1px dashed var(--divider-color, rgba(127,127,127,0.16)); padding: 3px 0; }
        .k { color: var(--secondary-text-color); }
        .v { font-weight: 600; text-align: right; word-break: break-word; }
        .table-wrap { overflow-x: auto; border: 1px solid var(--divider-color, rgba(127,127,127,0.2)); border-radius: 8px; }
        table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
        th { text-align: left; font-weight: 600; padding: 7px 8px; background: var(--secondary-background-color, rgba(127,127,127,0.08)); border-bottom: 1px solid var(--divider-color, rgba(127,127,127,0.2)); }
        td { padding: 5px 8px; border-bottom: 1px solid var(--divider-color, rgba(127,127,127,0.12)); }
        tr:last-child td { border-bottom: none; }
        .dot-col { width: 22px; text-align: center; }
        .dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; }
        .id-col { width: 34px; font-family: monospace; color: var(--secondary-text-color); }
        .val-col { text-align: right; font-weight: 600; font-family: monospace; white-space: nowrap; }
      </style>
      <ha-card>
        ${tabsHtml}
        <div class="top-title">
          <div class="title-left">
            <span class="model">${escapeHtml(a.model || "Накопитель")}</span>
            <span class="cap">${escapeHtml(a.capacity_gb ? `${a.capacity_gb} ГБ` : "")}${a.device ? ` · ${escapeHtml(a.device)}` : ""}</span>
          </div>
          <button type="button" class="refresh-btn" id="cdi-refresh" ${this._refreshing ? "disabled" : ""}>
            ${this._refreshing ? "Обновление…" : "↻ Обновить"}
          </button>
        </div>
        <div class="summary-grid">
          <div class="left-boxes">
            <div class="kpi-box" style="background:${healthBg}; color:${healthColor}">
              <div class="kpi-label">Техсостояние</div>
              <div class="kpi-main">${escapeHtml(stateObj.state)}</div>
              <div class="kpi-sub">${healthPct !== null ? `${healthPct} %` : "—"}</div>
              ${healthPct !== null ? `<div class="life-bar"><div class="life-fill" style="width:${healthPct}%; background:${healthColor}"></div></div>` : ""}
            </div>
            <div class="kpi-box" style="background:${tempBg}; color:${tempColor}">
              <div class="kpi-label">Температура</div>
              <div class="kpi-main">${hasTemp ? `${temp} °C` : "—"}</div>
            </div>
          </div>
          <div class="info-grid">
            <div class="kv"><span class="k">Прошивка</span><span class="v">${escapeHtml(a.firmware || "—")}</span></div>
            <div class="kv"><span class="k">Всего чтений</span><span class="v">${escapeHtml(a.host_reads_formatted || "—")}</span></div>
            <div class="kv"><span class="k">Серийный №</span><span class="v">${escapeHtml(a.serial || "—")}</span></div>
            <div class="kv"><span class="k">Всего записей</span><span class="v">${escapeHtml(a.host_writes_formatted || "—")}</span></div>
            <div class="kv"><span class="k">Интерфейс</span><span class="v">${escapeHtml(a.interface || "—")}</span></div>
            <div class="kv"><span class="k">Включений</span><span class="v">${escapeHtml(a.power_cycles ?? "—")}</span></div>
            <div class="kv"><span class="k">Резерв (Spare)</span><span class="v">${escapeHtml(a.available_spare ?? "—")} %</span></div>
            <div class="kv"><span class="k">Время работы</span><span class="v">${escapeHtml(a.power_on_formatted || "—")}</span></div>
            <div class="kv"><span class="k">Небез. отключений</span><span class="v">${escapeHtml(a.unsafe_shutdowns ?? "—")}</span></div>
            <div class="kv"><span class="k">Ошибки носителя</span><span class="v">${escapeHtml(a.media_errors ?? "—")}</span></div>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th></th>
                <th>ID</th>
                <th>Имя атрибута S.M.A.R.T.</th>
                <th style="text-align:right">Значение</th>
              </tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
      </ha-card>
    `;

    const btn = this.shadowRoot.getElementById("cdi-refresh");
    if (btn) {
      btn.addEventListener("click", () => this._handleRefresh());
    }
    this.shadowRoot.querySelectorAll(".disk-tab").forEach((el) => {
      el.addEventListener("click", () => {
        this._selectedEntity = el.getAttribute("data-eid");
        this._lastSig = null;
        this._render();
      });
    });
  }
}

class CrystalDiskCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...(config || {}) };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _render() {
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
    }
    const candidates = Object.keys(this._hass?.states || {})
      .filter((id) => id.startsWith("sensor.") && Array.isArray(this._hass.states[id]?.attributes?.smart_attributes))
      .sort();
    const current = this._config?.entity || candidates[0] || "";
    const options = candidates
      .map((id) => `<option value="${escapeHtml(id)}" ${id === current ? "selected" : ""}>${escapeHtml(id)}</option>`)
      .join("");

    this.shadowRoot.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:8px;padding:8px 0">
        <label style="font-weight:600;font-size:13px">Объект диска (sensor.*_tekhsostoianie)</label>
        <select id="entity-select" style="padding:8px;border-radius:6px;border:1px solid var(--divider-color,#ccc)">
          ${options || `<option value="${escapeHtml(current)}">${escapeHtml(current)}</option>`}
        </select>
      </div>
    `;
    const sel = this.shadowRoot.getElementById("entity-select");
    if (sel) {
      sel.addEventListener("change", (ev) => {
        const next = { ...this._config, entity: ev.target.value };
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: next }, bubbles: true, composed: true }));
      });
    }
  }
}

if (!customElements.get("crystal-disk-card")) {
  customElements.define("crystal-disk-card", CrystalDiskCard);
}
if (!customElements.get("crystal-disk-card-editor")) {
  customElements.define("crystal-disk-card-editor", CrystalDiskCardEditor);
}
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "crystal-disk-card")) {
  window.customCards.push({
    type: "crystal-disk-card",
    name: "CrystalDiskInfo Card",
    description: "Отображение SMART-состояния накопителя Raspberry Pi в стиле CrystalDiskInfo",
    preview: true,
  });
}
