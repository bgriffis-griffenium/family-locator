# Changelog

## 0.3.0
- **Permissions per login.** Admins can choose who each Home Assistant login sees on the map, whether it sees trip
  history (everyone's, only its own, or none) and whether it can follow someone live. Family Locator checks this
  inside Home Assistant for every request. Logins that existed before this update keep full access; new logins start
  with "only their own trips, no live". (Thanks @iacsha, #3)
- **Tap a person to follow them live.** Tapping someone zooms to where they are and follows them. Trips stay in the
  list until you tap one; closing a trip goes back to following. Add `on_person_tap: trail` to keep the old view.
  (Thanks @rainman149, #6)
- **Status above every pin** on the map, like "Driving · 45 mph" or "School · 20 min". (Thanks @HQOFIQ, #7)
- **km/h and km** when Home Assistant uses the metric system, including crash alerts (or set `units:` on the card). (Thanks @HQOFIQ and @whistleon, #7, #8)
- **Map-only mode** (`map_only: true`) for a full-screen map on phones. (#7)
- **Status sensor** per person (`sensor.family_locator_<name>_status`: "At School since 3:15 PM", "Driving", "No signal") for phone home-screen widgets. (#7)
- **Fixed:** with more than one person on the map, every pin after the first was drawn too low.
- Tapping someone with no phone no longer shows "Loading trips…" forever.
- **People without a phone are left off the map and People list automatically** (wall displays, MQTT logins).
- **Wall displays see everything by default:** a login without a phone sees everyone, all trips and live follow,
  like an admin, but can't change anything. An admin can still limit it.
- **Hide people from the map**, such as logins made for MQTT or other apps (admins: tap them → Hide from map), or with
  the card's new `exclude:` option.
- **The map library now ships with the integration** instead of loading from unpkg.com, so the map works without
  that CDN and no outside code runs inside Home Assistant. (Thanks @iacsha, #4)
- The `family_locator.watch` and `family_locator.test_crash_alert` actions are admin-only when a person runs them.
  Automations and scripts are unaffected.
- **Other trackers on the map:** new card option `trackers:` shows trackers that aren't a person, such as Traccar or a car tracker. (Thanks @whistleon, #8)
- **iPhone setup fixed:** the setup page now shows the iPhone step to turn on **Allow external configuration** in OwnTracks (Settings → Remote Control). Newer OwnTracks for iPhone has it off by default, which caused "URI or file configuration not allowed". (Thanks @richsimpson, #9)
- **Tidier Phones list:** it folds into one line ("3 phones · all connected"). Tap it to open, then tap a phone for New phone or Remove.
- First automated tests.

## 0.2.1
- Family Locator icon on the Integrations page and in HACS (Home Assistant 2026.3 and newer).
- The setup message now mentions Tailscale and links to the remote-access guide properly.
- Automatic checks (HACS and Home Assistant hassfest) run on every change.

## 0.2.0 (first public release)
- End-to-end encryption for every phone set up with a link (new key per link, no downgrade).
- Off-road aware trip lines: stretches away from roads are drawn exactly as recorded.
- Crash check with alarm, spoken warning, 30 s reminder and 60 s family alert; safe test action.
- "No signal" vs "Phone dead" using the Home Assistant app to check on quiet phones; near-live battery.
- Drive time and distance home by road.
- Driving / Walking status, saved place names, trips with filled-in no-signal gaps.
- Smart alerts (arrives, leaves, not there by a time, chosen days).
- One-time 24-hour setup links for iPhone and Android, kid accounts.
- The map card loads automatically with the integration.
