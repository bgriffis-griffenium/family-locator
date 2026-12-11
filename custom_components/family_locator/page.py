"""The setup page a family member opens from their setup link."""

from __future__ import annotations

import html
import json
from typing import Any

from .i18n import tr

IOS_STORE = "https://apps.apple.com/app/owntracks/id692424691"
ANDROID_STORE = "https://play.google.com/store/apps/details?id=org.owntracks.android"

CSS = """
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,system-ui,Segoe UI,Roboto,sans-serif;
background:#0f1720;color:#e8eef5;line-height:1.45}
.wrap{max-width:520px;margin:0 auto;padding:28px 20px 48px}
h1{font-size:26px;margin:6px 0 4px}.sub{color:#9fb0c3;margin:0 0 22px}
.logo{width:54px;height:54px;border-radius:16px;background:linear-gradient(135deg,#3b82f6,#22c55e);
display:flex;align-items:center;justify-content:center;font-size:28px}
.step{background:#17212c;border:1px solid #243344;border-radius:16px;padding:16px 16px 18px;margin:14px 0}
.num{display:inline-flex;width:26px;height:26px;border-radius:50%;background:#3b82f6;color:#fff;
font-weight:700;align-items:center;justify-content:center;margin-right:8px;font-size:14px}
.step h2{font-size:18px;margin:0 0 8px;display:flex;align-items:center}
.btn{display:block;text-align:center;padding:15px;border-radius:12px;background:#3b82f6;color:#fff;
font-weight:700;text-decoration:none;font-size:17px;margin-top:10px}
.btn.alt{background:#243344}.btn.go{background:#22c55e;font-size:19px}
ul{margin:6px 0 0;padding-left:20px}li{margin:6px 0}b{color:#fff}
.note{color:#9fb0c3;font-size:14px;margin-top:8px}
.tabs{display:flex;gap:8px;margin-bottom:8px}.tabs button{flex:1;padding:10px;border-radius:10px;border:1px solid #243344;
background:#0f1720;color:#9fb0c3;font-weight:600}.tabs button.on{background:#243344;color:#fff}
.hide{display:none}
"""

ANDROID_PERMS = (
    "When asked about location, choose <b>Allow all the time</b> and keep <b>Use precise location</b> on.",
    "Allow <b>notifications</b> (Android needs this to keep tracking in the background).",
    "Settings &rarr; Apps &rarr; OwnTracks &rarr; Battery &rarr; <b>Unrestricted</b>.",
    "Don't want the OwnTracks notification showing all the time? Settings &rarr; Apps &rarr; OwnTracks &rarr; Notifications &rarr; turn off <b>Ongoing</b> (and <b>Errors</b> if you like). Tracking keeps running.",
    "Done. You never need to open OwnTracks again.",
)

IOS_PERMS = (
    "Settings &rarr; OwnTracks &rarr; Location &rarr; <b>Always</b>, and turn <b>Precise Location</b> on.",
    "Settings &rarr; OwnTracks &rarr; <b>Background App Refresh</b> on.",
    "<b>Don't swipe OwnTracks closed</b> in the app switcher, or iPhone stops waking it.",
    "Low Power Mode slows updates down.",
    "In the <b>Home Assistant</b> app's notification settings, allow <b>Critical Alerts</b> so a crash check can sound even on silent.",
    "Done. You never need to open OwnTracks again.",
)


def _list(items: tuple[str, ...], lang: str) -> str:
    return "<ul>" + "".join(f"<li>{tr(i, lang)}</li>" for i in items) + "</ul>"


def render_page(
    member: dict[str, Any] | None, link: str | None, user_agent: str, cfg: dict[str, Any] | None = None, lang: str = "en"
) -> str:
    T = lambda text, **v: tr(text, lang, **v)
    if member is None or link is None:
        body = f"""
<div class="logo">📍</div><h1>{T("This link has expired")}</h1>
<p class="sub">{T("Setup links work once and expire after a day. Ask the person who sent it for a new one.")}</p>"""
        return _doc("Family Locator", body, lang)

    ios = any(k in user_agent for k in ("iPhone", "iPad", "iPod"))
    name = html.escape(member["name"].split(" ")[0])
    link_attr = html.escape(link, quote=True)
    body = f"""
<div class="logo">📍</div>
<h1>{T("Hi {name}! Join Family Locator", name=name)}</h1>
<p class="sub">{T("Two minutes, one time. After this, your phone shares its location with your family automatically.")}</p>

<div class="step"><h2><span class="num">1</span>{T("Install OwnTracks")}</h2>
<div>{T("It's a free, private location app. Install it, open it once, then come back to this page.")}</div>
<a class="btn {'alt' if not ios else ''}" href="{IOS_STORE}">{T("Get it on the App Store (iPhone)")}</a>
<a class="btn {'alt' if ios else ''}" href="{ANDROID_STORE}">{T("Get it on Google Play (Android)")}</a>
</div>

<div class="step"><h2><span class="num">2</span>{T("Connect")}</h2>
<div class="tabs"><button id="tca" class="{'' if ios else 'on'}" onclick="sc('a')">Android</button>
<button id="tci" class="{'on' if ios else ''}" onclick="sc('i')">iPhone</button></div>
<div id="ca" class="{'hide' if ios else ''}">{T("<b>First:</b> in OwnTracks open &#9776; &rarr; Preferences &rarr; Remote Control and turn on <b>Allow external configuration</b> (tap Enable). You can turn it back off once your phone is connected.")}</div>
<div id="ci" class="{'' if ios else 'hide'}">{T("<b>First:</b> in OwnTracks tap the <b>&#9432;</b> button on the map, then <b>Settings</b> &rarr; <b>Remote Control</b> and turn on <b>Allow external configuration</b> (tap <b>Continue</b>). Without this, OwnTracks says &ldquo;URI or file configuration not allowed&rdquo;. You can turn it back off once your phone is connected.")}
<div class="note">{T("If OwnTracks says &ldquo;You need to setup your own OwnTracks server&rdquo;, just tap <b>Continue</b>. Your family's Home Assistant is the server, and the button below sets it up.")}</div></div>
<div style="margin-top:10px">{T("Then come back here and tap the button. OwnTracks opens and sets itself up. If it asks to import a configuration, tap <b>Import</b> / <b>OK</b>.")}</div>
<a class="btn go" id="go" href="{link_attr}">{T("Connect my phone")}</a>
<div class="note" id="lock" style="display:none">&#128274; {T("Your location will be encrypted on your phone, so only your family's Home Assistant can read it.")}</div>
<div class="note">{T("This link is just for you. It stops working once your phone connects.")}</div>
</div>

<div class="step"><h2><span class="num">3</span>{T("Allow location")}</h2>
<div class="tabs"><button id="ta" class="{'' if ios else 'on'}" onclick="sh('a')">Android</button>
<button id="ti" class="{'on' if ios else ''}" onclick="sh('i')">iPhone</button></div>
<div id="pa" class="{'hide' if ios else ''}">{_list(ANDROID_PERMS, lang)}</div>
<div id="pi" class="{'' if ios else 'hide'}">{_list(IOS_PERMS, lang)}</div>
</div>
<script>function sh(w){{for(const k of ['a','i']){{document.getElementById('p'+k).classList.toggle('hide',k!==w);
document.getElementById('t'+k).classList.toggle('on',k===w)}}}}
function sc(w){{for(const k of ['a','i']){{document.getElementById('c'+k).classList.toggle('hide',k!==w);
document.getElementById('tc'+k).classList.toggle('on',k===w)}}}}</script>
"""
    if cfg is not None:
        # The encryption key is in this page's #fragment, which never leaves the browser.
        # Add it to the OwnTracks settings here, on the phone.
        cfg_js = json.dumps(cfg, separators=(",", ":")).replace("</", "<\\/")
        body += (
            "<script>(function(){var k=new URLSearchParams(location.hash.slice(1)).get('k');"
            f"var c={cfg_js};if(!k)return;c.encryptionKey=k;"
            "var b=btoa(unescape(encodeURIComponent(JSON.stringify(c))));"
            "document.getElementById('go').href='owntracks:///config?inline='+encodeURIComponent(b);"
            "document.getElementById('lock').style.display='block';})();</script>"
        )
    return _doc(T("Join Family Locator"), body, lang)


def _doc(title: str, body: str, lang: str = "en") -> str:
    return (
        f"<!DOCTYPE html><html lang='{html.escape(lang)}'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<meta name='robots' content='noindex'>"
        f"<title>{html.escape(title)}</title><style>{CSS}</style></head>"
        f"<body><div class='wrap'>{body}</div></body></html>"
    )
