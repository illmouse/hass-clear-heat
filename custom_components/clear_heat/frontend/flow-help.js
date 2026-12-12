/* Native field help for ClearHeat only. No DOM observers or panel. */
(() => {
  const domain = "clear_heat";
  const patched = Symbol.for("clear_heat.flowHelp");

  function isHeatingFlow(field) {
    let node = field;
    while (node) {
      if (node.localName === "step-flow-form") {
        const type = node.flowConfig?.flowType;
        return (type === "config_flow" && node.step?.handler === domain) ||
          (type === "options_flow" && node.domain === domain);
      }
      node = node.parentNode || node.host;
    }
    return false;
  }

  // Lit accepts TemplateResult objects; preserve helpers which are themselves
  // templates (HA uses ha-markdown), rather than converting them to text/HTML.
  function template(strings, ...values) {
    return { _$litType$: 1, strings, values };
  }

  // data_description convention: brief + separator + summary line + Markdown.
  // Only strings and HA ha-markdown content bindings are split; no unsafe HTML.
  const helpSeparator = '\n\n<!-- hass-clear-heat-help -->\n';
  function splitHelp(helper) {
    let text = helper;
    if (typeof text !== 'string') {
      if (helper?._$litType$ !== 1 || !Array.isArray(helper.strings) ||
          !Array.isArray(helper.values) ||
          !/<ha-markdown\b/.test(helper.strings.join(''))) return null;
      const bindings = helper.strings.flatMap((part, index) =>
        /\.content\s*=\s*$/.test(part) ? [index] : []);
      if (bindings.length !== 1) return null;
      text = helper.values[bindings[0]];
    }
    if (typeof text !== 'string') return null;
    const index = text.indexOf(helpSeparator);
    if (index < 0) return null;
    const brief = text.slice(0, index).trim();
    const documentation = text.slice(index + helpSeparator.length);
    const newline = documentation.indexOf('\n');
    if (!brief || newline < 1 || !documentation.slice(newline).trim()) return null;
    return { brief, summary: documentation.slice(0, newline).trim(),
      markdown: documentation.slice(newline).trim() };
  }

  async function patchField(name) {
    const registry = window.customElements;
    await registry.whenDefined(name);
    const prototype = registry.get(name)?.prototype;
    if (!prototype || Object.hasOwn(prototype, patched) || typeof prototype.render !== "function") {
      return;
    }
    const render = prototype.render;
    Object.defineProperty(prototype, patched, { value: true });
    prototype.render = function (...args) {
      if (!isHeatingFlow(this) || !this.helper) {
        return render.apply(this, args);
      }
      const helper = this.helper;
      const help = splitHelp(helper);
      const brief = help?.brief ?? helper;
      const descriptor = Object.getOwnPropertyDescriptor(this, "helper");
      let field;
      // Do not invoke Lit's reactive setter during rendering. The native control
      // keeps its value, listeners, validation, focus, and disabled semantics.
      Object.defineProperty(this, "helper", {
        configurable: true,
        value: template`<span class="hass-clear-heat-accessible-help" style="position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap">${brief}</span>`,
      });
      try {
        field = render.apply(this, args);
      } finally {
        if (descriptor) {
          Object.defineProperty(this, "helper", descriptor);
        } else {
          delete this.helper;
        }
      }
      return template`${field}<div
        class="hass-clear-heat-field-help"
        aria-hidden="true"
        style="display:block;margin:4px 0 0;padding:0;color:var(--secondary-text-color);font-size:14px;line-height:1.6;overflow-wrap:anywhere;min-width:0;max-width:100%"
      >${brief}</div>${help ? template`<details class="hass-clear-heat-documentation"
        style="margin:6px 0 12px;min-width:0;max-width:100%;font-size:15px;line-height:1.6;overflow-wrap:anywhere;color:var(--primary-text-color)">
        <summary style="cursor:pointer;padding:6px 0;color:var(--primary-color)">${help.summary}</summary>
        <ha-markdown .content=${help.markdown} .hass=${this.hass}
          style="display:block;max-width:100%;overflow-x:auto;font-size:15px;line-height:1.6"></ha-markdown>
      </details>` : ""}`;
    };
  }

  // Lazy primitive definitions may finish their first render before whenDefined
  // resolves. Refresh only fields of this scoped form after their definition.
  async function patchForm() {
    const registry = window.customElements;
    await registry.whenDefined("ha-form");
    const prototype = registry.get("ha-form").prototype;
    if (Object.hasOwn(prototype, patched)) return;
    Object.defineProperty(prototype, patched, { value: true });
    const updated = prototype.updated;
    prototype.updated = function (...args) {
      updated?.apply(this, args);
      if (!isHeatingFlow(this)) return;
      for (const field of this.shadowRoot?.querySelector(".root")?.children || []) {
        if (field.localName === "ha-selector" || field.localName.startsWith("ha-form-")) {
          void registry.whenDefined(field.localName).then(() => field.requestUpdate?.());
        }
      }
    };
  }
  void patchForm();

  async function patchInput() {
    const registry = window.customElements;
    await registry.whenDefined("ha-input");
    const prototype = registry.get("ha-input").prototype;
    if (Object.hasOwn(prototype, patched)) return;
    Object.defineProperty(prototype, patched, { value: true });
    const render = prototype.render;
    prototype.render = function (...args) {
      const result = render.apply(this, args);
      if (!isHeatingFlow(this) || !this.hint?.strings?.join("").includes("hass-clear-heat-accessible-help")) return result;
      return template`${result}<style>
        :host { --ha-input-padding-bottom: 0px; }
        wa-input:not(.invalid)::part(hint) {
          position: absolute; width: 1px; height: 1px;
          overflow: hidden; clip-path: inset(50%); margin: 0;
        }
      </style>`;
    };
  }
  void patchInput();

  // ha-selector covers all selector variants. These primitive fields are used
  // by HA's serialized voluptuous schemas, including nested advanced sections.
  for (const name of [
    "ha-selector",
    "ha-form-boolean",
    "ha-form-float",
    "ha-form-integer",
    "ha-form-string",
    "ha-form-select",
    "ha-form-multi_select",
  ]) {
    void patchField(name);
  }
})();
