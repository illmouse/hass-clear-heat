/* Run with: node --test tests/test_flow_help.cjs */
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('custom_components/clear_heat/frontend/flow-help.js', 'utf8');

async function setup() {
  const classes = new Map();
  const waiting = new Map();
  const registry = {
    whenDefined(name) {
      if (classes.has(name)) return Promise.resolve();
      return new Promise(resolve => waiting.set(name, resolve));
    },
    get: name => classes.get(name),
    define(name, constructor) {
      classes.set(name, constructor);
      waiting.get(name)?.();
    },
  };
  const context = vm.createContext({ window: { customElements: registry } });
  vm.runInContext(source, context);
  class Field {
    constructor(flow) {
      this.parentNode = { host: { parentNode: flow } };
      this._helper = { markdown: 'Original help' };
      this.value = 19;
      this.writes = 0;
    }
    get helper() { return this._helper; }
    set helper(value) { this.writes++; this._helper = value; }
    render() { return { helper: this.helper, value: this.value, field: this }; }
  }
  registry.define('ha-selector', Field);
  await new Promise(setImmediate);
  return { Field, context };
}

const flow = (type, handler, domain) => ({
  localName: 'step-flow-form', flowConfig: { flowType: type }, step: { handler }, domain,
});

test('native config and entry-domain options hoist the original helper below the field', async () => {
  const { Field } = await setup();
  for (const owner of [flow('config_flow', 'clear_heat'), flow('options_flow', 'entry-id', 'clear_heat')]) {
    const field = new Field(owner);
    const helper = field.helper;
    const result = field.render();
    assert.equal(result._$litType$, 1);
    assert.equal(result.values[0].helper.values[0], helper);
    assert.equal(result.values[0].value, 19);
    assert.equal(result.values[0].field, field);
    assert.equal(result.values[1], helper);
    assert.match(result.strings.join(''), /margin:4px 0 0;padding:0/);
    assert.equal(field.helper, helper);
    assert.equal(field.writes, 0);
    field.helper = 'Updated translation';
    assert.equal(field.render().values[1], 'Updated translation');
  }
});

test('unrelated flows, repairs and standalone forms retain original native rendering', async () => {
  const { Field } = await setup();
  for (const owner of [undefined, flow('config_flow', 'other', 'clear_heat'), flow('options_flow', 'clear_heat', 'other'), flow('repair_flow', 'clear_heat', 'clear_heat')]) {
    const field = new Field(owner);
    assert.equal(field.render().helper, field.helper);
    assert.equal(field.writes, 0);
  }
});

test('empty helpers remain native and repeated module execution does not double wrap', async () => {
  const { Field, context } = await setup();
  vm.runInContext(source, context);
  await new Promise(setImmediate);
  const field = new Field(flow('config_flow', 'clear_heat'));
  assert.equal(field.render().values[0].value, 19);
  field.helper = '';
  assert.equal(field.render().helper, '');
  assert.equal(Object.hasOwn(field, 'helper'), false);
});

test('a throwing native renderer restores the reactive helper descriptor', async () => {
  const { Field } = await setup();
  const field = new Field(flow('config_flow', 'clear_heat'));
  const helper = field.helper;
  Object.defineProperty(field, 'value', { get() { throw new Error('render failed'); } });
  assert.throws(() => field.render(), /render failed/);
  assert.equal(field.helper, helper);
  assert.equal(Object.hasOwn(field, 'helper'), false);
});

test('native primitive first update requests one bounded refresh after definition', async () => {
  const classes = new Map();
  const pending = new Map();
  const registry = {
    whenDefined(name) {
      return classes.has(name) ? Promise.resolve() : new Promise(resolve => pending.set(name, resolve));
    },
    get: name => classes.get(name),
  };
  const context = vm.createContext({ window: { customElements: registry } });
  vm.runInContext(source, context);
  class Form { updated() { this.nativeUpdates = (this.nativeUpdates || 0) + 1; } }
  classes.set('ha-form', Form);pending.get('ha-form')();
  class Primitive { render() { return { helper: this.helper }; } }
  for (const name of ['ha-form-float', 'ha-form-boolean']) {
    class Field extends Primitive {}
    classes.set(name, Field);pending.get(name)();
  }
  await new Promise(setImmediate);
  for (const name of ['ha-form-float', 'ha-form-boolean']) {
    const field = new (classes.get(name))();
    field.localName = name;field.helper = 'Native help';
    const form = new Form();form.parentNode = flow('options_flow','entry-id','clear_heat');
    field.parentNode = form;
    let requests = 0;field.requestUpdate = () => requests++;
    form.shadowRoot = { querySelector: () => ({ children: [field] }) };
    form.updated();await new Promise(setImmediate);
    assert.equal(requests, 1);assert.equal(form.nativeUpdates, 1);
    assert.equal(field.render().values[1], 'Native help');
    form.parentNode = flow('options_flow','entry-id','other');
    form.updated();await new Promise(setImmediate);
    assert.equal(requests, 1);assert.equal(field.render().helper, 'Native help');
  }
});

test('input spacing hook applies only to moved hints in ClearHeat flows', async () => {
  class Input { render() { return this.original; } }
  const context = vm.createContext({ window: { customElements: {
    whenDefined: name => name === 'ha-input' ? Promise.resolve() : new Promise(() => {}),
    get: () => Input,
  } } });
  vm.runInContext(source, context);await new Promise(setImmediate);
  const input = new Input();input.original = { native: true };
  input.parentNode = flow('options_flow','entry-id','clear_heat');
  input.hint = 'A different native hint';
  assert.equal(input.render(), input.original);
  input.hint = { strings: ['<span class=hass-clear-heat-accessible-help>', '</span>'] };
  const result = input.render();
  assert.equal(result.values[0], input.original);
  assert.ok(result.strings.join('').includes('wa-input:not(.invalid)::part(hint)'));
  input.parentNode = flow('options_flow','entry-id','other');
  assert.equal(input.render(), input.original);
});

const separator = '\n\n<!-- hass-clear-heat-help -->\n';
const documented = 'Purpose; 1–30 minutes.' + separator + 'About this setting\n**Details**\n\n- First\n- Second';

test('documented strings split brief from accessible collapsed Markdown', async () => {
  const { Field } = await setup();
  const field = new Field(flow('config_flow', 'clear_heat'));
  field.helper = documented;
  const result = field.render();
  assert.equal(result.values[0].helper.values[0], 'Purpose; 1–30 minutes.');
  assert.equal(result.values[1], 'Purpose; 1–30 minutes.');
  const details = result.values[2];
  const markup = details.strings.join('');
  assert.match(markup, /<details/);
  assert.match(markup, /<summary/);
  assert.doesNotMatch(markup, /aria-hidden| open[=> ]|unsafeHTML/);
  assert.match(markup, /font-size:15px;line-height:1.6/);
  assert.equal(details.values[0], 'About this setting');
  assert.equal(details.values[1], '**Details**\n\n- First\n- Second');
  assert.equal(field.helper, documented);
  assert.equal(field.writes, 1);
});

test('HA ha-markdown content TemplateResult is parsed without serializing HTML', async () => {
  const { Field } = await setup();
  const field = new Field(flow('options_flow', 'entry', 'clear_heat'));
  const original = { _$litType$: 1, strings: ['<ha-markdown .content=', ' .hass=', '></ha-markdown>'], values: [documented, {}] };
  field.helper = original;
  assert.equal(field.render().values[1], 'Purpose; 1–30 minutes.');
  assert.equal(field.helper, original);
  original.values[0] = '<script>alert(1)</script>';
  assert.equal(field.render().values[1], original);
});

test('malformed convention and unknown templates remain unchanged', async () => {
  const { Field } = await setup();
  const field = new Field(flow('config_flow', 'clear_heat'));
  for (const helper of ['Brief' + separator + 'No body', { _$litType$: 1, strings: ['<div>', '</div>'], values: [documented] }]) {
    field.helper = helper;
    assert.equal(field.render().values[1], helper);
    assert.equal(field.render().values[2], '');
  }
});
