// The SOS button and the low battery alert, with no browser.
const fs = require('fs'), assert = require('assert');
const src = fs.readFileSync('custom_components/clan_radar/frontend/clan-radar.js', 'utf8');
const tr = (s, v) => s.replace(/\{(\w+)\}/g, (_, k) => v[k]);
const esc = (s) => String(s);
const cut = (from, to) => src.slice(src.indexOf(from), src.indexOf(to));
const button = new Function('WEB_PORTAL', 'tr', 'esc', `return ({ ${cut('    _sosButtonHtml(pid) {', '    _ciButtonHtml(pid) {')} })._sosButtonHtml;`)(false, tr, esc);
const card = (extra = {}, confirm = null) => button.call({ _ci: { members: ['m'] }, _fl: [{ id: 'm', ...extra }], _confirm: confirm }, undefined);
assert.match(card(), /data-act="sos".*>SOS</);
assert.match(card({}, 'sos:m'), /Tap again to send SOS/);
assert.match(card({ sos: 123 }), /data-act="sos-ok"/);
assert.strictEqual(button.call({ _ci: { members: [] } }, undefined), '');

const build = new Function('tr', 'peopleOf', 'U', 'fmtClock', 'ANY_PLACE', 'NOT_A_DAY_OFF', 'subsOf', 'noticeTag', 'location',
  `return ({ ${cut('    _ruleAutomation(id, r) {', '    _newAlert(person) {')} })._ruleAutomation;`)(tr, (r) => r.people, {}, (t) => t, 'any', () => ({}), () => ({ u: ['mobile_app_x'] }), (i) => i, { pathname: '/map' });
const self = { _zoneName: () => '', _first: () => 'Sam', _ruleText: () => 'x', _flMemberOf: (p) => (p === 'person.sam' ? 'sam' : null) };
const rule = { type: 'low_battery', level: 15, people: ['person.sam'], days: [0, 1, 2, 3, 4, 5, 6] };
const a = build.call(self, 'cr_1', rule);
assert.deepStrictEqual(a.triggers, [{ trigger: 'numeric_state', entity_id: ['sensor.clan_radar_sam_battery_level'], below: 15 }]);
assert.strictEqual(a.actions[0].data.message, "Sam's phone battery is below 15%");
assert.throws(() => build.call(self, 'cr_2', { ...rule, people: ['person.other'] }), /no phone on the map/);
console.log('OK - SOS button and low battery alert');
