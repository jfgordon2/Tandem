# Project screenshots

These PNGs illustrate the current Tandem UI in the repository's root README. They are renders
of the implemented screens with sample data, rather than screenshots of the HTML design mocks.
The driving screens use a schematic road instead of a camera recording.

| Published image | Render output | Scene in `../../tools/render/` |
| --- | --- | --- |
| `navigation.png` | `onroad_nav.png` | `scene_onroad_port.py` |
| `home.png` | `stage4-home-weather.png` | `scene_home.py` |
| `settings.png` | `hub.png` | `scene_driving.py` |
| `everyday.png` | `driving.png` | `scene_driving.py` |
| `destinations.png` | `destinations.png` | `scene_destinations.py` |
| `voice.png` | `voicelistening.png` | `scene_destinations.py` |
| `newlimit.png` | `stage4-onroad-new-limit.png` | `scene_onroad_port.py` |
| `developer.png` | `onroaddev.png` | `scene_developer.py` |

To refresh them, render the scenes as the root [AGENTS.md](../../../../../AGENTS.md) describes (Screenshots step 2),
then copy the outputs here under the published names as optimized RGB PNGs at 2160 by 1080 pixels. Look at each image
before committing it, and keep the root README's captions in sync.

The full render output belongs in `tools/out/`, which stays out of Git. Release's animated tour
(`interface-tour.gif`) isn't made on this branch yet: its generator hasn't been ported.
