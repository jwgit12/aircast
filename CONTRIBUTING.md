# Contributing to AirCast

Please open an issue before a large change. Include the Windows version, speaker model and software version, the selected mode and steps to reproduce. Remove speaker names, IP addresses, device identifiers, usernames and other private information from reports. Do not attach audio, credentials or local configuration files.

## Code map

- `aircast.py` owns the Tk interface, tray, optional per-user startup and the UI event queue.
- `session.py` manages a single route, automatic cable detection, the bounded startup buffer and cancellation. The worker owns audio resources.
- `volume.py` sends explicit speaker-volume requests on the active AirPlay session. Never replay a previous hardware level when reconnecting.
- `engine.py` discovers receivers, captures WASAPI loopback, converts PCM and streams with pyatv. It uses version-specific APIs. Test on hardware before changing the pyatv or srptools pins.
- `assets.py` regenerates the icon and speaker illustration. The README image uses an example speaker and documentation address.
- `build.py` creates a Windows folder with replaceable libraries and third-party notices. `sources.py` fetches version-matched library sources from PyPI.

## Before opening a pull request

Use the Python 3.13 environment in the README. Run `python -m unittest -v`, `ruff check .` and `ruff format --check .`. Keep tests independent of hardware and local settings. Include a short explanation of user-visible changes and any manual testing.

For audio or UI changes, try these checks when you have compatible hardware.

1. Launch without a speaker. Check that you can rescan and enter a local address.
2. Select a test speaker and play the chime at a low volume. Verify that Stop and Quit release it.
3. Mirror a playback device. Change the stream level and check that local volume is unchanged. Lower HomePod volume a few points, confirm it on the speaker, then restore it. Check that external changes appear and that reconnecting sends no volume command.
4. Route one app to the stereo cable and leave a second app on another device. Check that only the first is audible on the speaker. Pause for more than 18 seconds and resume.
5. Check tray restore, disconnect and reconnect, and opt-in sign-in behavior. Restore your original audio settings afterward.

## Releases

Build from a clean checkout and virtual environment on Windows x64. Run `python build.py` and `python sources.py`. Test the extracted ZIP on a fresh machine when possible. Attach the application ZIP, library sources and SHA-256 checksums to the matching Git tag. Never include a virtual driver, private route configuration or the build environment.
