# Runs hub.py's pause and SOS paths with Home Assistant stubbed out: python3 tests/pause_hub_check.py
import sys, types, asyncio, time, importlib.abc, importlib.machinery
from unittest.mock import MagicMock, AsyncMock
class Any_(types.ModuleType):
    def __getattr__(s, n):
        if n.startswith('__'): raise AttributeError(n)
        if n == 'callback' or n.startswith('async_register_'): v = lambda f=None,*a,**k: f
        elif n[0].isupper() and not n.isupper(): v = type(n, (), {'__init__': lambda self,*a,**k: None, '__class_getitem__': classmethod(lambda c,i: c)})
        else: v = MagicMock()
        setattr(s, n, v); return v
class F(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(s, name, path=None, target=None):
        if name.split('.')[0] in ('homeassistant','voluptuous','aiohttp','nacl','yaml','pyicloud','yarl','cryptography'):
            return importlib.machinery.ModuleSpec(name, s, is_package=True)
    def create_module(s, spec): m = Any_(spec.name); m.__path__ = []; return m
    def exec_module(s, m): pass
sys.meta_path.insert(0, F())
import dataclasses  # Python 3.9 here: no slots=
_dc = dataclasses.dataclass
def dc(cls=None, **k):
    k.pop('slots', None); k.pop('kw_only', None); return _dc(cls, **k) if cls else _dc(**k)
dataclasses.dataclass = dc
pkg = types.ModuleType('cr'); pkg.__path__ = ['custom_components/clan_radar']; sys.modules['cr'] = pkg
sys.modules['cr.addresses'] = Any_('cr.addresses')  # needs Python 3.10
from cr import hub, pause
from datetime import datetime

sent = []
hub.async_dispatcher_send = lambda hass, sig: sent.append(sig)
hub.dt_util.now = lambda: datetime.now().astimezone()
fl = hub.ClanRadar.__new__(hub.ClanRadar)
mid = 'brian'
fl.data = {'members': {mid: {'id': mid, 'name': 'Brian', 'tid': 'BG'}, 'o': {'id':'o','name':'Other','tid':'OT'}}, 'invites': {}}
now = int(time.time())
fl.last = {mid: {'tst': now - 10, 'lat': 1.0, 'lon': 2.0, 'acc': 5, 'vel': 40, 'batt': 80}}
for a in ('_recent','_held_spots','drive','watch_until','_unreachable','_pending','_stays','_point_locks','_batt_at','_ot_seen','_contact','other_seen','_app_active','held','_app_charging'):
    setattr(fl, a, {} )
fl._app_active = set(); fl.held = set(); fl._removing = set(); fl.safety = None; fl.findmy = None
fl._save = AsyncMock(); fl._set_mode = MagicMock(); fl.hass = MagicMock()

async def main():
    await fl.async_pause(mid, 'indefinite')
    assert fl.hidden(mid) and fl.pin(mid) is None and fl.speed_mph(mid) == 0.0 and fl.motion(mid) is None
    assert fl.status(mid)['status'] == 'paused'
    assert all(c.get('topic') != f'owntracks/{mid}/phone' for c in fl._reply('o'))
    fl.db = MagicMock(); fl.hass = MagicMock()
    stored = await fl._add_point(mid, {'lat': 1.1, 'lon': 2.1, 'tst': int(time.time()) + 1})
    assert stored is False and not fl.db.add.called
    await fl.async_resume(mid)
    assert fl.hidden(mid), 'the old spot must not come back before a new report'
    assert {'_type':'cmd','action':'reportLocation'} in fl._pending[mid]
    fl.last[mid] = {'tst': int(time.time()) + 2, 'lat': 3.0, 'lon': 4.0, 'acc': 5}
    assert not fl.hidden(mid)
    assert any(c.get('lat') == 3.0 for c in fl._reply('o'))
    print('OK - hub pause paths')
    await sos_paths()

async def sos_paths():
    from cr import sos, checkin
    calls = []
    async def call(domain, svc, data, **k): calls.append((svc, data['title']))
    fl.hass = MagicMock(); fl.hass.services.async_call = call
    admin = types.SimpleNamespace(id='wife', is_admin=True, is_active=True, system_generated=False)
    fl.hass.auth.async_get_users = AsyncMock(return_value=[admin])
    fl.sos, fl.sos_sent = {}, {}
    fl.is_kid = lambda m: False
    fl._companion = lambda m: (None,)
    fl.pin = lambda m: {'lat': 3.0, 'lon': 4.0}
    fl.open_card = lambda: {}
    fl.clock = lambda t: '3:00 PM'
    checkin.resolve_member = lambda f, u, m=None: mid
    checkin.owned_phones = lambda f, uid, by_hook=None: [{'svc': 'mobile_app_' + uid}]
    checkin.owner_user_id = lambda f, m: None
    me = types.SimpleNamespace(id='brian')
    await fl.async_pause(mid, 'indefinite')
    r = await sos.async_send(fl, me, mid)
    assert r == {'sent': 1, 'again': False} and calls[0][0] == 'mobile_app_wife', (r, calls)
    assert not pause.active(fl.members[mid]), 'SOS ends the pause'
    assert (await sos.async_send(fl, me, mid))['again'] and len(calls) == 1, 'a second tap rings nobody again'
    assert sos.active(fl, mid)
    await sos.async_ok(fl, me, mid)
    assert len(calls) == 2 and not sos.active(fl, mid)
    fl.hass.auth.async_get_users = AsyncMock(return_value=[])
    assert (await sos.async_send(fl, me, mid))['sent'] == 0, 'say so when nobody can be reached'
    print('OK - SOS')
asyncio.run(main())
