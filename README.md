# Tandem

**Driver assistance, with the essentials in view.**

Tandem is a personal fork of [StarPilot](https://gitlab.com/StarPilotHQ/starpilot), built on
[comma.ai's openpilot](https://github.com/commaai/openpilot). Its design language is
**Essentials**: fewer choices, useful defaults, and clear explanations of what the car is doing.
I built this for my own preferences, and I do not encourage others to use it.

This is the **`development`** branch: Tandem being ported onto StarPilot 7. Until the port is done,
[`release`](https://github.com/jfgordon2/Tandem/tree/release) stays on StarPilot 6.

[Port progress](openpilot/selfdrive/ui/tandem/PORTING.md) · [Development guide](openpilot/selfdrive/ui/tandem/README.md) · [Report a problem](https://github.com/jfgordon2/Tandem/issues)

[![Navigating with a next-turn card, arrival time, time and distance left, and End route in the bar](openpilot/selfdrive/ui/tandem/assets/screenshots/navigation.png)](openpilot/selfdrive/ui/tandem/assets/screenshots/navigation.png)

Screens are renders of the built interface with sample data. Driving views use a schematic road.

## What makes Tandem different

Tandem brings StarPilot's settings, alerts, and driving information into a consistent interface.
StarPilot continues to provide the driving logic, vehicle integrations, and underlying settings.

- **The essentials while driving.** Speed, the speed limit, directions, and cruise controls stay
  in view. Short status messages explain slowing, stopping, and paused assistance. A steering arc
  shows how much steering is being used, with a Help steer alert at the limit.
- **Settings that start simple.** Four tabs group Driving, Device, Connections, and Software.
  Search finds settings by name or meaning. Driving styles set following gap, acceleration, and
  braking together; Tuner Mode opens the individual controls.
- **Speed limits on your terms.** Show limits or match them, choose where limits come from and in
  what order, choose whether higher and lower limits need confirmation, and let MAX follow each new
  limit.
- **Weather ahead.** A status chip warns before rain, snow, or storms start and says when
  they should stop. Parked, the home screen shows the next 12 hours.
- **Navigation from the home screen.** Search for a place, pick a favorite, and preview the route
  before starting. Voice typing runs on the device, parked or driving.
- **A consistent look throughout.** Figtree type, shared controls, and plain language carry through
  setup, the parked home screen, settings, the keyboard, and alerts.
- **Control over diagnostics.** Automatic crash and diagnostics reporting is off. You can still
  send a report explicitly. Drive-log and video uploads have their own setting.

## Around the interface

| Parked home | Driving settings |
| --- | --- |
| [![Parked home with vehicle status, a 12-hour weather forecast, navigation, and an update notice](openpilot/selfdrive/ui/tandem/assets/screenshots/home.png)](openpilot/selfdrive/ui/tandem/assets/screenshots/home.png) | [![Driving hub with six settings groups, search, and power-user controls](openpilot/selfdrive/ui/tandem/assets/screenshots/settings.png)](openpilot/selfdrive/ui/tandem/assets/screenshots/settings.png) |
| Vehicle and device status, the next 12 hours of weather, destinations, and updates. | Everyday settings together, with more detail when you want it. |

| Speed and steering | Where to? |
| --- | --- |
| [![Everyday speed and steering settings with driving styles, speed limit sources and confirmations](openpilot/selfdrive/ui/tandem/assets/screenshots/everyday.png)](openpilot/selfdrive/ui/tandem/assets/screenshots/everyday.png) | [![Destination picker with Home, Work, favorites, and recent places](openpilot/selfdrive/ui/tandem/assets/screenshots/destinations.png)](openpilot/selfdrive/ui/tandem/assets/screenshots/destinations.png) |
| Driving style, speed limits, and lane changes in one place. | Saved places and recent destinations, a tap away. |

| Voice typing | A new speed limit |
| --- | --- |
| [![Voice typing listening for a destination, with a level meter and a Type instead button](openpilot/selfdrive/ui/tandem/assets/screenshots/voice.png)](openpilot/selfdrive/ui/tandem/assets/screenshots/voice.png) | [![A new 55 limit offered with Ignore and Match, while driving at 45](openpilot/selfdrive/ui/tandem/assets/screenshots/newlimit.png)](openpilot/selfdrive/ui/tandem/assets/screenshots/newlimit.png) |
| Speak a place or a setting; it's transcribed on the device. | A higher limit waits for you when you've asked it to. |

| Developer View |
| --- |
| [![Developer View with lead, device, and controls metrics beside the road, a metrics strip above the bar, and the lead car's distance tag](openpilot/selfdrive/ui/tandem/assets/screenshots/developer.png)](openpilot/selfdrive/ui/tandem/assets/screenshots/developer.png) |
| The lead car, device, and controls in numbers, behind one switch. |

## Using Tandem

In general, it would be inappropriate to use this fork over StarPilot directly. Knowing that, if you want to try it anyway,
here's what you need to know:

Tandem's default branch and release channel is **`release`**, on StarPilot 6. **`development`** is the StarPilot 7 port:
it is used daily but still changing, and [PORTING.md](openpilot/selfdrive/ui/tandem/PORTING.md) lists what's ported so far.

### Installing

On the comma device's setup screen, choose **Custom Software** and enter:

```
jfgordon2/development
```

To reach the setup screen on a device that already runs openpilot or a fork, use Settings › Software › Uninstall first.

A device already on StarPilot can switch over SSH instead, keeping its settings:

```sh
cd /data/openpilot
git remote set-url origin https://github.com/jfgordon2/Tandem.git
git fetch origin development
git checkout -B development origin/development   # set aside local changes first (git stash) if it refuses
sudo reboot
```

Tandem inherits StarPilot 7's vehicle support, driving models, tuning, navigation, Bluetooth controls, StarPort
(Android Auto), and Galaxy remote access. Available features depend on the vehicle and hardware. The
[StarPilot wiki](https://wiki.firestar.link) covers upstream hardware, installation, and configuration;
its repository and branch references describe StarPilot, so use Tandem's when installing this fork.

## Development

```sh
git clone --branch development https://github.com/jfgordon2/Tandem.git
cd Tandem
git remote add upstream https://gitlab.com/StarPilotHQ/starpilot.git
```

On this branch the code lives under `openpilot/`. With the host dependencies installed, `./c3` runs the large UI
and `./c4` runs the small UI; `./build` produces device binaries using the configured sysroot and toolchain. Use
`./c3` for Tandem's Essentials UI.

Tandem's UI lives in [`openpilot/selfdrive/ui/tandem/`](openpilot/selfdrive/ui/tandem/), and its supporting code
lives in [`openpilot/starpilot/tandem/`](openpilot/starpilot/tandem/). Start with the
[development guide](openpilot/selfdrive/ui/tandem/README.md) for components, screen implementations, screenshot
tools, and upstream integration points. [AGENTS.md](AGENTS.md) documents the design, ownership, and verification
rules, including setup and running the tests:

```sh
BIG=1 .venv/bin/python -m pytest -q -c /dev/null --confcutdir=openpilot/selfdrive/ui/tandem openpilot/selfdrive/ui/tandem/tests
.venv/bin/ruff check openpilot/selfdrive/ui/tandem openpilot/starpilot/tandem
```

Upstream updates come from `StarPilotHQ/StarPilot`'s `stable` branch, StarPilot 7's releases. Keep Tandem changes in
its own modules where possible, and record the small upstream hooks in the development guide so future merges can
reapply them.

## Upstream and credits

Tandem builds on the work of StarPilot, comma.ai's openpilot, FrogPilot, and their contributors.
openpilot provides the foundation for lane centering, adaptive cruise control, lane change
assistance, and driver monitoring; StarPilot adds its vehicle integrations, controllers, and tuning.

Inherited Ford support includes substantial adaptations from
[BluePilot](https://github.com/BluePilotDev/bluepilot/tree/bp-7.0), principally developed by
[Alan Polk](https://github.com/alan-polk) with additional BluePilot contributors. Hyundai, Kia, and
Genesis angle steering and related support include adaptations from
[sunnypilot](https://github.com/sunnypilot/sunnypilot/tree/hkg-angle-steering-2025) and its
[opendbc angle-steering branch](https://github.com/sunnypilot/opendbc/tree/hkg-angle-steering-2025).

See [CREDITS.md](CREDITS.md) for code provenance and contributors. Upstream projects and contributors
do not maintain or endorse Tandem; please direct Tandem support requests to this repository.

## Third-party notices

- Portions of this software include modified versions of Google's Material Design Icons under
  the Apache License 2.0. A copy is included in [LICENSE-MDI](LICENSE-MDI).
- Ford support includes software adapted from BluePilot's `bp-7.0` branch. Its standard MIT notice
  and separate custom SUNNYPILOT LLC notice are preserved in
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- Hyundai, Kia, and Genesis support includes software adapted directly from sunnypilot's HKG
  angle-steering branch and sunnypilot/opendbc. Applicable notices are preserved in
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

> This project uses software from Haibin Wen and SUNNYPILOT LLC and is licensed under a custom license requiring permission for use.
