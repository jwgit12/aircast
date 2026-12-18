# AirCast

Stream audio from Windows to a HomePod over AirPlay 2. Mirror an existing playback device, or send just one app to the speaker while everything else stays on your headphones.

**[Download AirCast for Windows x64](https://github.com/jwgit12/aircast/releases/latest/download/AirCast-Windows-x64.zip)** · [Release notes and checksums](https://github.com/jwgit12/aircast/releases/latest) · [Report a problem](https://github.com/jwgit12/aircast/issues)

<img src="docs/aircast.png" alt="AirCast with a Living Room HomePod and the stereo virtual cable selected" width="420">

AirCast is an independent Windows audio sender. It is unrelated to similarly named TV receiver apps.

## First listen

1. Download the Windows ZIP and **extract the whole folder**. Open **AirCast.exe** beside its `_internal` folder. This is an unsigned community build. You can also build from source below.
2. Connect your PC and HomePod to the same trusted local network. Ethernet works. Choose the speaker from the HomePod list. Try **Rescan** or **Enter IP** if discovery misses it.
3. Choose **Test sound** to send three quiet rising notes. This can interrupt current playback on the speaker.
4. Choose your headphones or speakers under **Windows output** and click **Start mirroring**. Play music on that device. Audio continues locally, and the HomePod plays a delayed copy.

Mirroring includes calls, alerts and other apps using that output. For music alone, use the optional cable setup below. AirCast does not need an Apple account or subscription.

### Adjust volume during playback

**HomePod volume** (blue) changes the speaker itself over the active AirPlay connection. Start music first. Drag the thumb, click the track for a three-point step, or use the arrow keys for one-point steps. Right-click the tray icon for three-point adjustments. Click the tray icon or launch AirCast again to open the controls.

AirCast reads the speaker level when playback starts and checks it every few seconds. It never restores a saved speaker volume on connection. The percentage uses the AirPlay volume scale and can differ from Apple's display. Changes affect the physical speaker and can persist after playback. Start low. The blue control is inactive while waiting for audio, during the test chime or if the receiver cannot report its level.

**Stream level** (green) adjusts only the audio sent by AirCast. At 100% it sends the original level without adding gain. It does not change Windows volume or the HomePod setting.

### Send just Spotify or another app

The optional [VB-CABLE driver](https://vb-audio.com/Cable/) creates a separate playback device. Install it directly from VB-Audio and restart Windows as directed by the publisher. Check your default playback and microphone devices afterward, as driver installation can change both.

1. Choose your HomePod and **CABLE Input (VB-Audio Virtual Cable)** in AirCast. Use the stereo playback device. Leave **CABLE Output** and **CABLE In 16ch** alone. You can rename the stereo output in Windows Sound settings and rescan.
2. Click **Enable bridge**. AirCast waits for sound, connects automatically and releases the HomePod after 18 seconds of silence.
3. Open **Volume mixer**, start your music app and expand its entry. Set that app's output to the stereo cable. Leave your preferred headphones as the system default.
4. Choose **Hide in tray**. Click the wave icon to reopen AirCast. Closing the window quits the app.

To send music back to your headphones, change the music app's output to **Default**. Windows remembers app assignments. If the bridge is stopped or the speaker goes offline, audio routed to the cable will be silent.

The optional **Start cable bridge at sign-in** checkbox saves the selected speaker, cable and stream level for your Windows account. This is available in the packaged app for a stereo VB-CABLE route only. Uncheck and recheck it to save a different pair. Keep the extracted folder in place while enabled.

## Compatibility and troubleshooting

- **Target** • Windows 11 x64 and a single HomePod. The underlying sender was tested with a second-generation HomePod. Other models, stereo pairs and other AirPlay receivers have not been verified. There is no multi-room synchronization.
- **Access** • AirCast supports password-free AirPlay from the same network. [Apple's speaker settings](https://support.apple.com/en-ge/guide/homepod/apdb68d3dec5/homepod) apply to all HomePods in the Home. “Anyone on the Same Network” also lets other users of that network stream. Keep stricter access on networks you do not trust.
- **Discovery** • Guest Wi-Fi and network isolation can block discovery or playback. Try the speaker's local IPv4 address. A saved IP is only a hint. AirCast checks the advertised device identifier before connecting.
- **Latency** • Allow a few seconds for AirPlay and initial connection. Music is the intended use. Games, calls and video can sound out of sync. Protected audio can be silent.
- **No sound** • Verify the route in Windows Volume mixer, then check the app, stream and HomePod volume levels. Try **Test sound** with streaming stopped. If a device disconnects, stop, rescan and select it again.
- **Privacy** • Windows playback loopback supplies the sound. AirCast buffers audio in memory, does not open a microphone or record to disk, and sends audio to the selected receiver. It stores local preferences under `%LOCALAPPDATA%\AirCast\Desktop`. No telemetry or account is required. Discovery identifiers are not proof of identity. Use a trusted network.
- **Remove** • Return apps to Default, turn off sign-in launch, quit and remove the extracted folder. You can remove the preferences directory above. Uninstall the optional cable separately if no other software uses it.

## Build and test

Use CPython 3.13 x64 with Tk on Windows. From the repository root in PowerShell, run

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe aircast.py
```

Run `.\.venv\Scripts\python.exe build.py` to test and create `dist/AirCast-Windows-x64.zip`. Run `.\.venv\Scripts\python.exe sources.py` to download matching upstream library sources for redistribution. The latter requires access to PyPI. The offline unit tests and the packaged `--smoke-test` do not require a speaker or cable.

See [Contributing](CONTRIBUTING.md) for the architecture and manual acceptance tests.

## License and credits

Original AirCast code and artwork are [MIT licensed](LICENSE). AirCast uses [pyatv](https://pyatv.dev/), [PyAudioWPatch](https://github.com/s0d3s/PyAudioWPatch), [Python-SoXR](https://github.com/dofuuz/python-soxr), NumPy, Pillow and pystray. Third-party components retain their own licenses. The distribution includes notices and the release provides library sources. The pystray wheel contains Python source and can be opened as a ZIP.

VB-CABLE is separate donationware from VB-Audio. AirCast is an independent project with no affiliation with Apple, VB-Audio or Spotify. HomePod and AirPlay are trademarks of Apple Inc.
