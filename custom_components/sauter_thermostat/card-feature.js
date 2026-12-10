// Card feature showing the setpoint the heater is applying right now.
const TYPE = "sauter-internal-setpoint";

const getState = (hass, context) => hass?.states[context?.entity_id];
const isSupported = (hass, context) =>
  getState(hass, context)?.attributes.consigne_effective !== undefined;

class SauterInternalSetpoint extends HTMLElement {
  static getStubConfig() {
    return { type: `custom:${TYPE}` };
  }

  setConfig(config) {
    this._config = config;
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  set context(context) {
    this._context = context;
    this._render();
  }

  _render() {
    if (!this._hass || !this._context) return;
    if (!this._text) {
      this.style.cssText =
        "display:flex;align-items:center;justify-content:center;height:100%;" +
        "color:var(--secondary-text-color);font-size:14px;";
      this._text = document.createElement("span");
      this.append(this._text);
    }
    const state = getState(this._hass, this._context);
    const { niveau, consigne_effective: setpoint } = state?.attributes ?? {};
    const parts = [niveau];
    if (state?.state === "auto" && typeof setpoint === "number") {
      const value = setpoint.toLocaleString(this._hass.locale?.language, {
        minimumFractionDigits: 1,
      });
      parts.push(`consigne interne ${value} °C`);
    }
    this._text.textContent = parts.filter(Boolean).join(" · ");
  }
}

if (!customElements.get(TYPE)) {
  customElements.define(TYPE, SauterInternalSetpoint);
  window.customCardFeatures = window.customCardFeatures || [];
  window.customCardFeatures.push({
    type: TYPE,
    name: "Sauter : consigne interne",
    isSupported,
    configurable: false,
  });
}
