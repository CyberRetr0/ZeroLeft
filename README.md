<p align="center"><img src="docs/logo.svg" alt="Zero Left" width="300"></p>

<p align="center"><b>Stuck at 99% in Forza Horizon 6? See exactly which road you are missing.</b><br>
It reads your save and puts the missing roads, bonus boards, mascots, barn finds, treasure cars and landmarks on a map.</p>

<p align="center"><img src="docs/picture.png" alt="Zero Left showing 4 roads left on a map, with a list of hidden things still to find"></p>

## [Download Zero Left](https://github.com/CyberRetr0/ZeroLeft/releases/latest/download/ZeroLeft.zip)

Windows PC, with the game installed (Steam or Xbox app).

1. Unzip it and open **ZeroLeft.exe**. It finds your save and your game by itself.
2. Click **Take me there**. The map jumps to a road you are missing.
3. Drive the red part in the game. Next time you open Zero Left, it is gone from the list.

**It only reads. It never changes your save or your game, and it does not use the internet.**

### Windows will warn you
The app is not signed, so Windows may say "Windows protected your PC". Click **More info**, then **Run anyway**.
If you would rather not, build it yourself from this code (below).

### Can I get banned?
Nobody outside the makers of the game can promise you that. Zero Left does not touch the running game and changes nothing.
But it does unlock your save file to read it, which Microsoft's terms do not clearly allow, and the game warns players
about other programs running beside it. The safest way is to use Zero Left while the game is closed: look up the road, close Zero Left, then drive.
You use it at your own risk.

### Good to know
- So far it has been tested with one player's save on one Windows 11 PC. If it fails on yours, open an issue.
  **Never attach your save file**: it holds your Xbox ID.
- Speed traps, zones, trailblazers and danger signs are left out, because the game shows those itself.
- Treasure cars the game has not given a clue for yet stay hidden. No spoilers.

## Build it yourself
Python 3.12 on Windows:

```powershell
pip install -r requirements.txt
python tests/test_invented.py
python dev/build.py
```

The exe and the zip appear in `dist`. The test uses a made-up map and a made-up save, so it needs no game.

## Licence and thanks
Copyright (C) 2026 CyberRetr0. Free software under the [GNU GPL version 3](LICENSE), with no warranty.

How to read the save comes from [Forza Crypto Tool](https://github.com/DVS-code/Forza-Crypto-Tool) by DVS-code (GPL-3.0),
rewritten in Python and changed for this app. Everything else inside is listed in [licenses](licenses) and in the
`LICENSES.txt` that comes with the download.

## Not official
Zero Left is not made by, endorsed by or connected to Microsoft, Xbox, Playground Games or Turn 10.
The map in the picture is drawn from Forza Horizon 6 data, © Microsoft Corporation, used under Microsoft's
[Game Content Usage Rules](https://www.xbox.com/en-US/developers/rules).
This repository holds no game files.
