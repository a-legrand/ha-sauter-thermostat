// Show the setpoint the heater is applying right now, as a card feature and in
// the more-info dialog.
const TYPE = "sauter-internal-setpoint";
const MORE_INFO_TYPE = "sauter-more-info";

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
      Object.assign(this.style, {
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        height: this.style.height || "100%",
        color: "var(--secondary-text-color)",
        fontSize: "14px",
      });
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

// Named by the custom_ui_more_info attribute of the thermostats: the standard
// climate dialog, followed by the internal setpoint.
const MORE_INFO_PROPERTIES = ["hass", "stateObj", "entry", "editMode", "data"];

class SauterMoreInfo extends HTMLElement {
  connectedCallback() {
    if (this._content) return;
    // Set before this script was loaded, they would hide the accessors below.
    for (const name of MORE_INFO_PROPERTIES) {
      if (Object.hasOwn(this, name)) {
        const value = this[name];
        delete this[name];
        this[name] = value;
      }
    }
    this.style.cssText = "display:flex;flex-direction:column;flex:1;width:100%;";
    this._content = document.createElement("more-info-content");
    this._content.style.cssText = "display:flex;flex-direction:column;flex:1;";
    this._setpoint = document.createElement(TYPE);
    this.append(this._content, this._setpoint);
    this._setpoint.style.height = "auto";
    this._setpoint.style.marginTop = "16px";
    this._update();
  }

  _update() {
    if (!this._content || !this._hass || !this._stateObj) return;
    // Without the attribute, more-info-content renders the standard dialog.
    const { custom_ui_more_info: _, ...attributes } = this._stateObj.attributes;
    this._content.hass = this._hass;
    this._content.entry = this._entry;
    this._content.editMode = this._editMode;
    this._content.data = this._data;
    this._content.stateObj = { ...this._stateObj, attributes };
    this._setpoint.context = { entity_id: this._stateObj.entity_id };
    this._setpoint.hass = this._hass;
  }
}
for (const name of MORE_INFO_PROPERTIES) {
  Object.defineProperty(SauterMoreInfo.prototype, name, {
    get() {
      return this[`_${name}`];
    },
    set(value) {
      if (this[`_${name}`] === value) return;
      this[`_${name}`] = value;
      this._update();
    },
  });
}

if (!customElements.get(TYPE)) {
  customElements.define(TYPE, SauterInternalSetpoint);
  customElements.define(MORE_INFO_TYPE, SauterMoreInfo);
  window.customCardFeatures = window.customCardFeatures || [];
  window.customCardFeatures.push({
    type: TYPE,
    name: "Sauter : consigne interne",
    isSupported,
    configurable: false,
  });
}
