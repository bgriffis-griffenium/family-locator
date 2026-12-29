// The card's pause box and the person override, with no browser.
const fs = require('fs'), assert = require('assert');
const src = fs.readFileSync('custom_components/clan_radar/frontend/clan-radar.js', 'utf8');
const method = src.slice(src.indexOf('    _pauseBoxHtml(pid) {'), src.indexOf('    // Their own Home and travel mode (#116), on their page.'));
const tr = (s, v) => s.replace(/\{(\w+)\}/g, (_, k) => v[k]);
const esc = (s) => String(s);
const box = new Function('WEB_PORTAL', 'tr', 'esc', 'LOC', `return ({ ${method} })._pauseBoxHtml;`)(false, tr, esc, () => 'en-US');
const card = (m, { own = true, admin = false } = {}) => box.call({ _flOk: true, _fl: [m], _flMemberOf: () => m.id, _realAdmin: () => admin, _isKidPerson: () => false, _first: () => 'Sam', _isOwn: () => own }, 'person.sam');
assert.match(card({ id: 'm', may_pause: true }), /data-for="hour".*data-for="tomorrow".*data-for="indefinite"/);
assert.strictEqual(card({ id: 'm', may_pause: false, kid: true }), '');
assert.match(card({ id: 'm', may_pause: false, kid: true }, { own: false, admin: true }), /Let Sam pause location/);
assert.match(card({ id: 'm', pause: { until: null } }), /paused until turned back on.*pause-resume/);
assert.doesNotMatch(card({ id: 'm', pause: { until: null } }, { own: false }), /pause-resume/);

const view = src.slice(src.indexOf('  const flView = (h) => {'), src.indexOf('    for (const [pid, name] of Object.entries(flNames))'));
const flView = new Function('flCache', 'flOwnersKey', 'flHeldKey', 'flHeld', 'flOwners', `${view} return out || states; }; return flView;`)({}, '', '', {}, {});
const h = { states: {
  'person.sam': { state: 'home', attributes: { latitude: 1, longitude: 2, device_trackers: ['device_tracker.clan_radar_sam', 'device_tracker.sams_iphone'] } },
  'device_tracker.clan_radar_sam': { state: 'unknown', attributes: { member_id: 'sam', status: 'paused' } },
  'device_tracker.sams_iphone': { state: 'home', attributes: { latitude: 1, longitude: 2 } },
} };
const p = flView(h)['person.sam'];
assert.strictEqual(p.state, 'unknown');
assert.strictEqual(p.attributes.latitude, undefined);
console.log('OK - card pause box and paused person');
