# Tandem

Tandem is this fork of StarPilot. Its design language is **Essentials**: fewer choices and better defaults, with the car explaining what it's doing. This package holds the Essentials component library. The mocks, screenshots and tokens are in [`design/`](design/). It's built on raylib and the existing `Widget` base class. Screens are put together from these pieces instead of drawing with raylib directly.

This branch ports Tandem onto StarPilot 7. [`PORTING.md`](PORTING.md) tracks the stages. The component library, sidebar, parked Home and core driving overlays are ported.

Tandem sits on openpilot's original layout (`MainLayout`), not on StarPilot 7's own UI. On the big UI, `ui.py` takes `MainLayout`'s path while any Essentials screen is on (`screens.py`), and `MainLayout` gets each screen from `screens.py`. A screen not ported yet is openpilot's. `TANDEM_HOME`, `TANDEM_SETTINGS`, `TANDEM_ONROAD` and `TANDEM_SIDEBAR` set to `0` give openpilot's screen back; with all four `0`, or `STARPILOT_UI=upstream`, Tandem stays out and StarPilot 7 chooses its UI as it would without Tandem.

| Module | Contents |
| --- | --- |
| `fonts.py` | `font(face)`: maps upstream weight identifiers to our Figtree and Noto files, plus ExtraBold and JetBrains Mono. All load on first use without replacing upstream fonts. |
| `tokens.py` | Colors, type sizes, radii, layout sizes and timings in device pixels. `px()` converts mock pixels and `font_px()` converts mock font sizes. |
| `layout.py` | Rectangle math: `row`, `column`, `grid` (fixed sizes plus `FILL`), `inset`, `place`, `grow`. It doesn't draw. |
| `draw.py` | Rounded fills, single-line text (aligned and elided), captions, wrapped paragraphs, and `icon()`, which draws the mocks' line icons tinted. |
| `icons/` | The mocks' icons: `svg/` holds each one copied from the mocks, and the PNGs beside it are rasterized from them by `tools/build_icons.js` (needs Playwright's Chromium). |
| `base.py` | `Component`: a `Widget` with `preferred_size()`, plus a touch area grown to `MIN_TOUCH`. `resolve()` for values that may be getters. |
| `controls.py` | `Button`, `ButtonRow`, `ValueButton`, `ToggleButton`, `Switch`, `Segmented`, `ChoiceCards`, `Stepper`, `Slider`, `Badge`, `Chip`, `ProgressBar` |
| `rows.py` | `SettingRow`, `SectionHeader`, `Text`, `Banner`, `OptionList`, `Padded`, and `ListPanel`, which stacks rows with dividers, scrolls when they overflow, and can pin a footer |
| `chrome.py` | `BottomNav`, `Sidebar`, `PageHeader`, `HubTile`, `HubGrid`, and `SettingsPage`, which assembles a full screen |
| `blocks.py` | Layout blocks for the mocks' card layouts: `Stack`, `Card`, `Columns`, `Grid`, `Label`, `ValueLine`, `IconTitle`, `InfoCard`, `Field`, `Icon`, `Inline`, `Sized`, `Surface` |
| `overlays.py` | `Sheet` (slides up), `Dialog` (confirm; `Tone.DANGER` gives a destructive button), `Toast` |
| `scroll.py` | Gesture rejection for Tandem's lists; upstream's scroll panel keeps its behavior. |
| `i18n.py`, `arabic.py`, `thai.py` | Translation (see Translations), Arabic joining and right-to-left order, and Thai clusters. |
| `prefs.py` | Tandem's own on/off preferences, kept as marker files beside the params folder. |
| `screenshot.py` | On the device, `touch /tmp/tandem-screenshot` saves the screen as `/tmp/tandem-screenshot.png` (waking it first if it sleeps). From a computer, `tools/device_screenshot.sh <address> [out.png]`. Nothing is stored or uploaded. |
| `screens.py` | Where Tandem joins StarPilot 7's UI: `ui_selection()` for `ui.py`, and the screens `MainLayout` shows. |
| `home.py`, `home_layout.py` | Parked Home, weather, release notes and offroad alerts. StarPilot’s software and alert owners supply state and actions. |
| `sidebar.py` | The sidebar beside home and the onroad view (`design/home.html`, `onroadmenu.html`): upstream's `Sidebar`, redrawn, with a Maps row from StarPilot's map manager. |
| `onroad/view.py`, `onroad/overlay.py` | Standard and Larger onroad HUD and the existing camera and model. StarPilot owns speed-limit decisions, cruise actions and alerts. |
| `onroad/size.py` | Text Size (Larger) and Reduce Motion for the driving screen and the menu sidebar. |
| `tools/` | `shoot_mocks.js` (mock screenshots), `render/` (headless renders: `snap.py` and `scene_*.py`), `compare.py` (the mock-beside-build page), `build_icons.js`, the font builders (`bmfont.py`, `build_figtree_fonts.py`, `fallback_font.py`, `crop_font_atlases.py`, `thai_font.py`), `translations.py` and `typecheck.py`. |

## Conventions

- **Values may be getters.** Any `Bindable` argument takes either a plain value or a zero-argument callable that is read every frame. That lets a row stay in sync with Params without extra glue. Changes go out through `on_change` / `on_click` callbacks.
- **Containers lay out their children.** A container asks each child for `preferred_size(max_width)` and decides where it goes, so pages never hard-code positions.
- **Touch.** A control smaller than `MIN_TOUCH` (112 px) still responds across a 112 px area. Containers turn that off with `grow_touch_target = False`. Rows inside a `ListPanel` ignore taps that are really scrolls.
- **Text Size.** Display › All Screens › Text Size makes every screen about 30% larger (`design/larger-*.html`). `tokens.ZOOM` is read once when the screen starts, and `T.px()`, `T.font_px()` and the size tokens include it, so sizes worked out when a screen is built stay right; a change offers to restart the screen while parked (the manager restarts `ui` on exit). `T.pick(standard, larger)` is for layouts the larger mocks change rather than scale (the hub's two columns, the narrower sidebar), and `T.larger()` for the rest (a row's control under its label, 8 forecast hours). At Larger, `TitledPage`, `FillPage` and each of `Columns`' columns put their content in `blocks.Scrolls`, so cards that no longer fit (Offline Maps, Alerts' Volume) scroll, and everything in them checks the scroll's touch. A `Scrolls` whose content already scrolls (a `ListPanel`) draws it as it is: raylib's clip doesn't nest. The Turn Signal and Path Style cards shrink to the sheet's room. The driving screen keeps its own Larger (`onroad/size.py`, the `onroadlarge-*` mocks): it's built and drawn inside `T.standard()` (`@T.standard_sizes`), so its renders are pixel-identical at either size. Code the driving screen calls from outside its view needs the decorator too. Render at Larger with `TANDEM_TEXT_SIZE=larger`; tests start at Standard (`tests/conftest.py`).
- **Color and size only come from `tokens`.** If a screen needs a value that isn't there, add a token rather than a hex code.
- **Raylib.** UI code uses StarPilot 7's binding, `from openpilot.starpilot.ui.raylib import rl` (raylib 6). Its structs are plain values: they aren't callable and have no `ffi`.
- **Types and docstrings.** Every function in Tandem's code is annotated, and `tools/typecheck.py` (mypy over `openpilot/selfdrive/ui/tandem` and `openpilot/starpilot/tandem`) must pass. Docstrings use the Google format: every public class gets one, and so does any function whose name and types don't say enough, with `Args:`, `Returns:` and `Raises:` sections for what needs explaining. A one-line summary is enough when that says it all.
- **Text.** Use `draw.text`, `draw.caption` and `draw.paragraph`. They apply `FONT_SCALE` and elide with "…". The font atlases are pre-baked, so a character that isn't baked in draws as "?". Add it to `DESIGN_CHARS` in `tools/build_figtree_fonts.py` and run that script.

## Keeping merges easy

Tandem merges StarPilot 7's releases (`stable`, which replaced the `StarPilot` branch). New behavior, presentation, assets, tools and tests live in owned paths: `openpilot/selfdrive/ui/tandem/`, `openpilot/starpilot/tandem/`, the Figtree, JetBrains Mono and Noto font files and licenses, `AGENTS.md`, the root `README.md` (Tandem's; keep ours when a merge conflicts on it), and the top entry of `RELEASES.md`.

**Upstream integration:** every external edit is listed here. Each defaults to upstream's behavior.

| File | Integration |
| --- | --- |
| `openpilot/system/ui/lib/application.py` | `KEEP_FONT = False` and an empty `TEXT_SHAPERS` list. `font_fallback` skips the language-wide Noto fallback while `KEEP_FONT` is set, and the `rl.draw_text_ex` wrapper runs `TEXT_SHAPERS` over the text. Tandem sets both only while drawing its own text (`draw._own_font`) and restores them afterward. With Tandem enabled, `_load_fonts` puts Inter Medium and SemiBold in `_deferred_faces`, and `font()` loads one through `_load_face` (upstream's `_load_font`) on first use; `unload_assets` forgets them with the loaded fonts. Inter Regular, Bold, Unifont and the current fallback are ready at startup. |
| `openpilot/system/ui/lib/text_measure.py` | `measure_text_cached` runs `TEXT_SHAPERS` too, so measuring matches drawing. |
| `openpilot/system/ui/widgets/inputbox.py` | The font getter defaults to the native face for draw, measure, and cursor placement. The release keyboard overrides it with the Tandem face. |
| `openpilot/selfdrive/ui/ui.py` | `select_ui(...)` is wrapped in `screens.ui_selection(..., BIG_UI)`, which returns StarPilot's choice unchanged unless Tandem's screens are on, and then openpilot's layout with the reason logged. One line after `star = ...` sets `star, controllers` from `screens.star_input(layout, BIG_UI)` when StarPilot's own app isn't running: StarPilot's session for input only (`star_input.py`) and its controller runtime, so wheel buttons, favorites, controllers and Android Auto taps work on Tandem's screens; it gives `(None, None)` without Tandem's screens. `tests/test_star_input.py` fails when a merge changes what the session's input methods need. |
| `openpilot/selfdrive/ui/layouts/main.py` | `Sidebar`, `SIDEBAR_WIDTH`, `HomeLayout`, `SettingsLayout` and `AugmentedRoadView` are imported from `screens.py` under those names, so every call stays upstream's; each gives openpilot's widget when its switch is off. Before drawing, a view whose class has `requires_full_view` (Tandem's onroad view, for a critical alert) can close the sidebar through its existing visibility setter. |
| `prebuilt.json` | StarPilot's receipt for its prebuilt files. It covers almost every tracked file, Tandem's included, so every merge or change to a protected file refreshes it with `python3 openpilot/common/prebuilt_manifest.py .`; a device's fast update checks it. |
| `openpilot/selfdrive/ui/onroad/augmented_road_view.py` | The stock HUD is prepared by default. Tandem's camera view passes `stock_hud=False` to keep unused Inter faces and assets out of the driving HUD. |
| `openpilot/selfdrive/ui/layouts/sidebar.py` | Tandem's sidebar passes `stock_text=False` to use its own fonts. The native sidebar initializes its normal fonts as before. |
| `openpilot/system/manager/process_config.py` | The automatic uploader uses Tandem’s release Off, Parked and Always predicate. Missing preferences and the recovery switches leave the process on its native schedule. Network policy remains in the uploader. |
| `openpilot/starpilot/maps/operation_owner.py` | Dispatches Tandem’s local snapshot removal request to code that shares the native admission lock and parked authority. |
| `openpilot/starpilot/navigation/navtilesd.py` | Handles the local map removal request between tile writes and acknowledges cleanup to the parked map owner. |
| `openpilot/selfdrive/ui/soundd.py` | `main()` builds `starpilot/tandem/headroom.sound_type(Soundd)`: with Tandem's driving screen, a subclass that plays StarPilot's prompt chime once when the screen's Help steer warning starts (the `state.HEADROOM` snapshot) and nothing else is sounding or showing; `Soundd` itself with `TANDEM_ONROAD=0`. |
| `openpilot/starpilot/speed_limits/planner_host.py` | `SlcRuntime` is wrapped once in `starpilot/tandem/limit_sources.runtime_class`: on Tandem's screens, a subclass whose `_offer_policy` keeps lower-ranked sources out while Maps or Car, ranked above them, has a limit, and for 300 meters driven after it loses one. StarPilot's newest number wins as before with Highest or Lowest, for a camera ranked first (it remembers its last sign), and on every other screen, where `Runtime` itself runs. `starpilot/tandem/tests/test_limit_sources.py` fails if a merge drops the hook or changes the names it uses. With the driver's Mapbox switch on, the subclass also offers the limit `starpilot/tandem/online_limits.py` publishes, as StarPilot's `online` source, while Maps has none. |
| `openpilot/selfdrive/car/card.py` | On engaging, `target, initial` comes from `starpilot/tandem/limit_sources.engagement_target` instead of `physical_actions.engagement_target`, which it calls: on Tandem's screens a limit waiting to apply starts SET whichever source it's from, not only Maps. Limits that need confirming, and the Tesla set-speed rule, are StarPilot's as before. |
| `openpilot/starpilot/navigation/runtime.py` | `RouteRuntime._can_route(settings)` returns `bool(settings['token'])`, StarPilot's own "needs a key" test, and `update` asks it. `main()` builds `starpilot/tandem/routing/navigation.runtime_class(RouteRuntime)`: with offline routing on, a subclass that routes by the driver's order of providers (StarPilot's own Mapbox or Google fetch, and Valhalla on the device) and can route without a Mapbox key when offline data is ready; `RouteRuntime` itself with `TANDEM_ROUTING=0` or any Tandem screen switch off. The subclass's `update` also runs the Mapbox speed limit lookup (`starpilot/tandem/online_limits.py`) while its switch is on; it reads `mapdOut` (`speedLimit`, `wayId`, `roadName`, `wayName`, `wayRef`, `conditionalSpeedLimit`, `waySelectionType`, `roadStatus`), `NavigationOwner`'s `token` and StarPilot's `response_json`. Where Maps and a saved Mapbox limit differ, it lists the place on the device in `mapbox-disagreements.csv`, beside the saved places. The subclass is built over `starpilot/tandem/guidance.runtime_class(RouteRuntime)`, which keeps a passed turn on the card until the car turns, reroutes sooner after one, and hides and replaces a route that starts on another road; it reads `_may_reroute`, `joined`, `joined_route`, `route` and `NavigationRoute`'s `steps`, `starts`, `points` and `cumulative`. `main()` also passes its fix through `guidance.current`, which makes up the modem GPS's 0.6 s delay. |
| `openpilot/starpilot/navigation/route_engine.py` | `MapboxRouteEngine.fetch` takes `bearing_range=90`, StarPilot's own number, so `starpilot/tandem/guidance.py` can ask for a road nearer the car's heading first. |
| `openpilot/system/manager/process_config.py` | Imports `starpilot/tandem/routing/config.should_run` and adds the `tandem_routingd` process (Valhalla's broker) with it: it runs while StarPilot 7 has a destination, a map job is queued or running, or for two minutes after a route request, and never with offline routing off. |
| `openpilot/system/sentry.py` | Imports `starpilot/tandem/diagnostics.sentry_options` and passes it to `sdk.init`: Tandem's fork-wide policy keeps StarPilot's automatic crash reports on the device (it still writes its local crash logs). `starpilot/tandem/tests/test_diagnostics.py` fails if a merge drops the hook or StarPilot starts passing one of its keywords. |
| `openpilot/starpilot/sentry_mode/notifications.py` | The ntfy branch of `_send` calls `starpilot/tandem/ntfy_photo.post` instead of `requests.post`: a Sentry motion alert carries the event's first saved photo (wide, else cabin), as on StarPilot 6. Alerts without a photo go out as StarPilot sends them, and so does the text alone, at once, when the photo fails to send. StarPilot's `test_text_only_delivery_does_not_load_event_images` checks ntfy with a test alert instead of a motion one. `starpilot/tandem/tests/test_ntfy_photo.py` fails if a merge drops the hook. |
| `openpilot/system/athena/athenad.py` | `log_handler` returns first while `starpilot/tandem/diagnostics.AUTOMATIC_DIAGNOSTICS_ENABLED` is off: Tandem's fork-wide policy keeps the device's logs from being forwarded unattended. Uploads the driver asks for are unchanged. `starpilot/tandem/tests/test_diagnostics.py` fails if a merge drops it. |
| `openpilot/system/loggerd/uploader.py` | `list_upload_files` skips the `crash` folder while `AUTOMATIC_DIAGNOSTICS_ENABLED` is off, so native crash artifacts stay on the device; drive logs and video upload as before. `test_diagnostics.py` checks the hook (and, where the uploader imports, the behavior). |
| `openpilot/system/manager/process_config.py` | `usage_stats` (StarPilot's usage statistics reporter) is enabled only with `AUTOMATIC_DIAGNOSTICS_ENABLED`, so it doesn't start under Tandem's policy. `test_diagnostics.py` checks it. |
| `openpilot/system/manager/manager.py` | After upstream's testing-channel enrollment, calls `starpilot/tandem/driving_defaults.apply_smart_slowdowns_default` once at startup on the device. It turns Smart Slowdowns on (Automatic mode through StarPilot's `commit_mode`, and the curve speed controller) only for whichever of the two was never saved, so a saved choice stays. A `.tandem_smart_slowdowns_default_applied` marker beside the params folder keeps it from running again; Safe Mode or an unreadable setting leaves everything as it is until the next startup. Unlike most entries this changes upstream's default: StarPilot 7 starts in Stock with the curve speed controller off, and Stock shows no stop or slowdown chips on Tandem's driving screen. |
| `.github/workflows/*.yaml` except `tandem_routing_maps.yaml` | Each `on:` block is cut to `workflow_dispatch` (and `galaxy-phone-bridge.yaml` keeps `workflow_call`, which `tests.yaml` uses), as on release: none of StarPilot's or openpilot's CI, bots or publishers runs on its own in Tandem's repository. The writers keep their repository gates (`stale.yaml`, `jenkins-pr-trigger.yaml` to StarPilotHQ/StarPilot; `release.yaml`, `repo-maintenance.yaml` to commaai/openpilot). `tools/workflow_policy.py` pins every workflow by hash with a review note (`tools/workflow-policy.json`); `tests/test_workflow_policy.py` fails on a new, changed or missing one, on a dropped gate, and on any inherited trigger beyond those. After a merge that conflicts in an `on:` block, keep upstream's file and cut its triggers again. |
| `.github/workflows/tandem_routing_maps.yaml` | Tandem's own: the monthly (and manual) routing-data build and publication, a thin launcher for `openpilot/starpilot/tandem/routing/tools/` and `monthly_bootstrap.sh`. Scheduled builds run from the default branch's copy; `valhalla` pushes only review unless the commit message starts `[routing-build-check] `. Write jobs are gated to `jfgordon2/Tandem`. |
| `mapd_repo/cereal/gps.go` (and a new test beside it), `openpilot/starpilot/maps/provider/mapd`, `manifest.json` | Tandem's `starpilot/tandem/mapd/clock_retry.patch`. StarPilot's mapd shadow dates each GPS fix from a pair of clock reads and drops every cached fix when the pair is interrupted, which on a busy device happens about twice a minute and blanks the road; the patch re-reads an interrupted pair (up to four times) instead. StarPilot 7.0.3 keeps the current road through crossings itself, so Tandem's own fix for that was dropped. The program is rebuilt from the patched source with StarPilot's own packager by `starpilot/tandem/mapd/build.sh`. Unlike the other entries this changes upstream's behavior on every screen: mapd has no switch to hang it on. |
| `openpilot/common/vendor_manifest.py`, `tools/vendor/tests/test_manifest.py` | The source check no longer refuses a tracked file named `AGENTS.md` (it still refuses `.gitmodules`), so a device can install a branch that keeps Tandem's `AGENTS.md`. A dependency's own `AGENTS.md` stays out through its `exclude` list in `upstream-sync.json`. The tests check that `AGENTS.md` is allowed and `.gitmodules` refused. A device running a build with upstream's check refuses this branch until it's installed once by hand. |

**After a merge:** run `python3 selfdrive/ui/tandem/tools/workflow_policy.py`. For each workflow it names, review its triggers, permissions and commands in Tandem's repository, gate it if it would write here, add or update its note in `workflow-policy.json`, then record it with `--update`. StarPilot 7.1.0 ships `release_font_glyph_images` in its own raylib extension and releases every font's glyph images in
`application.py`'s `_load_font`, so Tandem no longer edits `raylib_extra.cc` or rebuilds `_raylib_extra.so`: keep
upstream's versions. Map removal uses names StarPilot's map owner and tile writer don't publish; `tests/test_map_removal_contract.py`
fails when a merge renames one. If a merge changes `mapd_repo/` or `openpilot/starpilot/maps/provider/`, keep
upstream's versions (both the source and the program), then run `starpilot/tandem/mapd/build.sh`: it reapplies
`clock_retry.patch` and rebuilds the program and manifest in a Linux ARM64 container with StarPilot's packager. Refresh
the patch if it no longer applies, and run mapd's tests (`go test ./...` in `mapd_repo`, in the same container).
`starpilot/tandem/tests/test_mapd_patch.py` fails while the patch is missing or the program wasn't rebuilt from the
source; StarPilot's launch check refuses a mismatched program, and then no map data arrives at all.

**Font atlases:** `openpilot/selfdrive/assets/.gitignore` ignores `fonts/*.fnt` and `fonts/*.png`, left from StarPilot 6's generator. Tandem's own atlases are committed with `git add -f` rather than by editing that file; once tracked, git keeps them. After rebuilding an atlas, `git add -f` it again.

StarPilot 7.1.0 releases every font's CPU glyph images after loading its atlas (`_load_font`). Tandem also defers Medium and SemiBold. Boot measurements with both changes are pending.

## Where the code differs from the mocks

- **Larger text:** `larger-home` shows home with Update ready alone; with Where to? beside it, the update card leaves out Notes at Larger (tapping the card opens them). Settings rows keep one subtitle line ending in …, where `larger-driving` wraps it. Switches stay beside their labels at any width. Map download progress leaves out the region tiles when no row fits, and the region picker has one column fewer.
- **Device › Power:** `devicepower`'s footnote says changes happen only while parked, but StarPilot 7 lets parked power,
  cooling and drive state change whenever settings are open (its System page does), so the code follows StarPilot and
  keeps only "New parked limits are confirmed before they save."
- **Display › Map (StarPilot 7):** `displaymap` isn't built. Its switch and sign style were StarPilot 6 settings that
  StarPilot 7 dropped; its Offline Maps link is in Speed & Steering › Navigation.
- **Offline Maps (StarPilot 7):** StarPilot 7 has no scheduled map refresh, so `valhalla2-maps-home`'s Keep up to date
  is Tandem's own schedule (`starpilot/tandem/routing/schedule.py`); Monthly waits for each month's routing build. One map
  job gets road data from StarPilot's map owner, a state at a time, then the shared routing download
  (`valhalla5-paired-*` showed both per state together).
- **Connections (StarPilot 7):** Car Audio & Devices (`connectionsaudio`) is Bluetooth Devices, with Paired and Nearby
  cards and a device sheet of Disconnect and Forget: StarPilot 7 has no openpilot sounds over Bluetooth, so the car
  audio switch and sound test are gone. Bluetooth Remote's actions are StarPilot's list, without Favorite 1-3.
- **Driving (StarPilot 7):** rows for settings StarPilot 7 dropped are gone (PORTING.md › the Driving tab). Display has
  Driving Screen and Path sections (Theme & Startup and Map aren't built); Path Style offers Standard, Rainbow and
  Acceleration. Vehicle adds Auto-Unlock Doors under Auto-Lock and lists StarPilot's wheel presses by its names. Tuner
  Mode shows StarPilot's tuning rows by their labels, and has no Bundle Overrides section. Rows StarPilot changes only
  while parked are dimmed while driving.
- **Stage 4 Settings:** the four-tab frame is from release. Unported pages currently show their openpilot panels. Device › RAM uses the release panel. The footer and report attachment match release. The release list scrolls to show the last process row.
- **Device › General:** the approved release capture is authoritative. The older General HTML still shows an Automatic Backups row. The built preview uses release’s five rows and Device rail with StarPilot 7’s language names.
- **Device › Backups:** the approved release capture is authoritative. The running release shows the saved snapshots and Back up now. The older HTML has a schedule row. The preview reuses the running release panel and confirmations.
- **Device › Storage & Data:** the preview reuses the release layout and rows. Offline Maps Delete uses the approved confirmation for all downloaded map formats.
  The native release dialog keeps its text spacing. The description wraps earlier than in the HTML mock.
- **Display › Theme** (`displaytheme.html`): the section is "Theme", with Path Style and Turn Signal. StarPilot 7
  dropped boot logos and the startup message, so their rows and "& Startup" are gone.

- **Stage 4 driving screen:** the stand-in road in the mock represents StarPilot’s live camera and model. Speed-limit confirmation waits for a wide enough road view when the sidebar is open.

- **Stage 4 Home:** the existing sidebar centers its Settings button label, and release notes use a scrollable list
  of plain paragraphs. Home shows the installed version while the updater has no confirmed result for the current branch.

- **The bar when space is tight** (`onroadbar-tight`): the order is the mock's, but its widths were estimates. At Standard,
  navigating with the menu open, the compass gives way and the street scrolls beside the trip estimates while MAX keeps
  − and + (the mock collapsed them so the whole street fit). At Larger with the menu open, MAX collapses so a 15-letter
  street fits (the mock kept − and +). A street keeps `STREET_ROOM` before the compass or weather give way for it, so a
  long name scrolls, as before, rather than taking them away. At Larger the menu's status rows that don't fit above its
  buttons are left out.

- **Sidebar, Maps row:** the mocks say "Up to date" for downloaded maps. StarPilot 7 selects a map snapshot and doesn't track updates, so the row says "Ready" when a map is selected. It says "Downloading" while the map manager downloads, installs or switches maps, and keeps its last answer while driving, when the map manager doesn't answer.

## Translations

Tandem's screens are written in English, and the text a driver reads is marked where it's written (`i18n.py`):

| Mark | For | Translated |
| --- | --- | --- |
| `N_("Driving Style")` | Text in tables, labels and constants | Where it's drawn, so a language change applies at once |
| `N_("Set up", context="action")` | English that means two things | The same, with its own entry |
| `t_("Sets {} options", count)` | Text built at runtime | Now, with the values in its `{}` holes |
| `tn_("{} alert", "{} alerts", n)` | Counts | Now, in each language's plural forms |

- **Catalog:** `translations/` is `release`'s, complete for every screen, ported or not. During the port, retain the existing entries when adding newly extracted strings. Rebuild the full catalog once every screen is ported.
- **Fonts:** each string is drawn in Figtree when Figtree has all its letters, otherwise in the Noto fallback. Figtree has no Vietnamese, which StarPilot 7 adds, so Vietnamese draws in the fallback. StarPilot 7 also drops Arabic from its language picker; Tandem's Arabic catalog stays until stage 4 decides the language list.
- **Fallback atlas:** rebuilt for StarPilot 7's translations from Noto Sans 500 Medium (`@expo-google-fonts` packages on npm). It leaves out Braille, which StarPilot 7 uses only for Galaxy's web drag handle ("Drag ⠿ to reorder"), and no Noto font has.

## Third-party

Figtree is © 2022 The Figtree Project Authors (<https://github.com/erikdkennedy/figtree>), used under the SIL Open Font License 1.1. The license text is in `openpilot/selfdrive/assets/fonts/Figtree-OFL.txt`. The `.ttf` files are unmodified; the `.fnt`/`.png` atlases are generated from them by `tools/build_figtree_fonts.py`. Noto Sans and JetBrains Mono are also under the SIL Open Font License 1.1 (`NotoSans-OFL.txt`, `JetBrainsMono-OFL.txt`).

`tools/bmfont.py` is StarPilot 6's `selfdrive/assets/fonts/process.py` (MIT, as openpilot), with its paths and fallback languages changed.
