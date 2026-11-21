# EFT Idler

<img src="assets/icon.png" width="96" align="right" alt="EFT Idler icon">

Keeps **Escape from Tarkov** open and connected while you are away. It launches the game, clicks through to the
menus, and every few minutes opens the flea market to prove the game is still talking to the server. If the
offers don't load, it closes the game and starts again.

| | |
|:--:|:--:|
| ![Main window](docs/window.png) | ![Settings](docs/settings.png) |

## Download

1. Go to the [**latest release**](../../releases/latest) and download `EFT-Idler.zip`.
2. Unzip it anywhere (keep the `EFT Idler.exe` and the `_internal` folder together).
3. Double-click `EFT Idler.exe` and accept the administrator prompt.

Nothing else needs installing: Python and every library are bundled.

**Requirements:** 64-bit Windows 10 or 11, a graphics driver with DirectX 11 (any PC that runs Tarkov has this),
Escape from Tarkov installed, and the game set to **Windowed** or **Borderless** (not exclusive fullscreen, which
cannot be read). The game's menus must be in English.

## What it does

```
start → launcher (Play) → profile screen → main menu → hideout → flea market (wait for offers)
every 10 minutes:  Character → Flea Market (wait for offers)
```

* **Connected check.** Each time the flea market opens, the idler waits up to 10 seconds for offers to appear.
  Offers on screen means the game is connected. No offers means it restarts the game and carries on.
* **Restarts.** It also restarts if the game process disappears, an error message appears, or the flea market
  button can't be found. When only the button is missing it closes just the game, waits for the launcher, dismisses
  the launcher's "User action required - report this error?" dialog by clicking **No**, and clicks **Play** again.
* **Profile.** On the "Select profile and mode" screen it picks **PvP Zone** (change this in `config.json`, below).
* **Account type.** **Steam** (default) starts the game through Steam. **BSG Launcher** starts the Battlestate Games
  launcher directly and clicks Play there. The BSG launcher mode has not been tested by the author on a standalone
  install: it shares all the logic after the launch step.

## Using it

The window starts the idler automatically. Buttons: **Start/Stop**, **Pause (F8)**, **Check now**, **Restart game**.
**Stop** also closes the game and the launcher (turn this off in Settings). Closing the window leaves them running.
`F8` pauses and resumes from anywhere, which is the way to take your mouse back, because the idler clicks in the game
window.

| Setting | Default | |
|---|---|---|
| Account type | Steam | Steam, or the Battlestate Games launcher |
| BSG launcher path | auto-detect | Only for the BSG launcher type |
| Interval (minutes) | 10 | Time between flea market checks |
| Flea timeout (seconds) | 10 | How long offers get to appear |
| Keep PC awake | on | Stops Windows sleeping while it runs |
| Monitor off while idling | off | Turns the monitor off between checks |
| Close game and launcher on Stop | on | Stop closes Tarkov, BattlEye and the launcher so the account can be started from another PC |
| Always on top | off | |

Settings are saved to `config.json` next to the exe. Advanced options (such as the profile card, `profile_card`, or the
on-screen text it looks for, `keywords`) can be edited there.

### Screen off, locked screen

* **Monitor off or display sleep: works.** Turn the monitor off, or tick *Monitor off while idling*. Keep the PC awake.
* **Locked PC: does not work.** Windows blocks all mouse and keyboard input to programs while the PC is locked, so the
  idler shows *PC locked - waiting* and carries on when you unlock. To idle unattended, set Windows not to lock when the
  screen turns off (Settings → Accounts → Sign-in options → *If you've been away...* → Never).

## Good to know

* **Administrator.** The idler asks for administrator rights so it can control the game even if it was started as
  administrator. Declining still works for a normal game.
* **First launch on a new PC.** It reads the game with Windows' built-in English text recognition. If that isn't
  installed (a PC set to another language), it installs it when run as administrator, which needs internet and takes a
  few minutes.
* **Windows SmartScreen / antivirus.** The exe is not code-signed, so Windows may say *"Windows protected your PC"*.
  Click **More info → Run anyway**. Some antivirus programs distrust any bundled Python program; if yours blocks it,
  allow the folder or build it yourself (below).
* **Only one copy** runs at a time.

## Troubleshooting

All files are written next to `EFT Idler.exe`.

| File | Contents |
|---|---|
| `startup.log` | Each step of start-up. If the window never appears, the last line says where it stopped. |
| `crash.log` | Written if the program crashes hard. |
| `idler.log` | What the idler did and saw (also shown in the window). |
| `debug/` | Screenshots and the text read from them when something was not recognised. Handy for bug reports. |

* **Window never appears:** open `startup.log`. A message about DirectX 11 means the graphics driver is missing or
  you are in a virtual machine.
* **Doesn't find a button:** the game is probably not on its normal screen, or it is in exclusive fullscreen or a
  different language. Check `debug/`.
* **The flea market never counts as loaded:** the text it looks for lives in `keywords` (`flea_screen`,
  `flea_loaded`) and may differ after a game update.

## Build it yourself

You need Windows and Python 3.10+.

```bat
build_exe.bat
```

This creates `dist\EFT Idler\` (the program folder) and `dist\EFT-Idler.zip`, and checks that every DLL it needs is
included. To run from source instead, `run.bat` installs the libraries next to the code and starts it.

```
main.py              entry point (asks for admin, starts the window)
eft_idler/
  idler.py           the state machine: launch → menus → flea checks → restarts
  gui.py             the window (Dear PyGui, styled like Dear ImGui)
  ocr.py             Windows OCR wrapper and text matching
  window.py          find, focus and capture the game window
  inputs.py          mouse and keyboard input
  game.py            launching and closing Tarkov and the launcher
  session.py         admin check, keep-awake, lock detection, monitor power
  deps.py            first-launch check for English OCR
  startup.py         start-up trace and crash log
tools/               icon generator and DLL checker
```

## Disclaimer

This is an unofficial tool, not affiliated with or endorsed by Battlestate Games. It reads the screen and sends
ordinary mouse clicks; it does not touch the game's memory or files. Even so, **automating the game client is against
Battlestate Games' terms, and the game uses BattlEye anti-cheat, so using this could put your account at risk. Use it
at your own risk.** *Escape from Tarkov* and *Battlestate Games* are trademarks of their respective owners. The
icon is original artwork.

## License

[MIT](LICENSE)
