# Hearthkeep

A cozy, careful mod manager for The Sims 4 on Windows.

Hearthkeep sorts your new downloads into the right folders, warns you when a game patch may have broken your script mods, tells you when a mod needs a pack or another mod you don't have, and helps you troubleshoot without risking your files.

Version 0.5.1. See [CHANGELOG.md](CHANGELOG.md) for what's new.

---

## Getting started

1. Go to the [latest release](https://github.com/kbaughs/hearthkeep/releases/latest) and download **Hearthkeep-Setup-<version>.exe**.
2. Run it. Windows may show a blue box saying "Windows protected your PC", because Hearthkeep is new and not signed by a paid certificate. Click **More info**, then **Run anyway**.
3. A short welcome setup walks you through four things: finding your Sims 4 folder (and creating Mods if you don't have one), choosing which downloads folders to watch, checking your packs, and picking light or dark mode.
4. **Already have lots of mods?** Open **Tidy Up** and press **Make a plan**. Hearthkeep shows where every file would go, folder by folder. Untick anything you want to keep as it is, then press **Organize**. Then press **Find duplicates** to clear out older copies.

After that, Hearthkeep tells you on Home when a new version is out. Press **Update now**, then **Restart**. Your mods and settings are never touched by an update.

Prefer not to install? Download **Hearthkeep-Windows-<version>.zip**, unzip it anywhere, and run `Hearthkeep.exe`.

**Before you start:** back up your Mods folder, or try Hearthkeep on a copy first (Settings, The Sims 4 folder). Hearthkeep is careful, but it's new.

---

## What each page does

| Page | What you can do |
|---|---|
| **Home** | See your collection as a bookshelf, what needs attention, and whether helper mods like XML Injector and Lot 51 Core Library are installed. Back up your Mods folder in seconds before you play. |
| **Arrivals** | See new downloads from your watched folders, where each file will go, and any warnings. Place them one at a time or all at once. |
| **Collection** | Browse every mod. Add tags, a picture, notes, its download page, and what packs or mods it needs. Pause, quarantine or delete any mod. Filter by type, tag, "Recently added" or "Flagged". Tick many mods to change them all at once. |
| **Tidy Up** | Organize an existing Mods folder from a plan you can review folder by folder. Find duplicates (exact copies, older versions, the same CC item in two files) and set aside the older ones. Bring mods over from another folder. Look through Set Aside and put things back. Empty Set Aside when you're sure. |
| **Checkup** | Fix common problems: script mods too deep to load, duplicates, old versions, zips and tray files in the wrong place, unsafe files, missing helper mods. Mark a file safe to stop seeing a warning about it. |
| **Updates** | See which script mods are older than the latest patch, which helper mods to keep current, and whether the pages you watch have changed. Press Update on a helper mod and Hearthkeep installs the download for you. |
| **Troubleshoot** | Scan for broken mods, back up, clear the game cache, create the Mods folder, remove all mods, or delete all mods. Read the game's error logs. |
| **History** | Every move Hearthkeep made, with Undo. |
| **Settings** | Theme, text size, folders, sorting rules, packs, updates and safety. |

---

## Where files go

| What you download | Where Hearthkeep puts it |
|---|---|
| A **script mod** (anything with a `.ts4script` file) | `Mods/Script Mods/`, along with the `.package` and settings files that came with it. This is one folder deep, which is the deepest script mods can go and still load. |
| **CAS** (hair, clothes, makeup) | `Mods/CAS/<Hair, Makeup, Skin, Accessories, Shoes, Clothing or Sliders & Presets>/<creator>/` |
| **Build/Buy** objects | `Mods/Build Buy/<creator>/` |
| **Gameplay** tuning mods | `Mods/Gameplay/<creator>/` |
| **Poses and animations** | `Mods/Poses & Animations/<creator>/` |
| **Overrides and defaults** | `Mods/Overrides & Defaults/<creator>/` |
| **Lots, rooms and households** (tray files) | `Tray/` |
| A **new version** of a mod you have | The same spot as the old one. The old copy is set aside, and your notes and tags carry over. Hearthkeep checks the contents to tell a new version from a different design with a similar name (like "Earrings V1" and "Earrings V2"), so variants are never replaced. |

Hearthkeep works out the type by reading inside each `.package` file, not just its name. You can rename every folder in Settings.

**Something in the wrong place?** Open it in Collection and press **Move to…**. Tick "always put this creator here" and Hearthkeep remembers. Your rules are listed in Settings, Sorting, where you can also add them by hand.

---

## Safety

- **Nothing is deleted without asking.** Files Hearthkeep removes go to `Documents/Hearthkeep/Set Aside`, and every move can be undone from History.
- **Organizing is previewed and undoable.** Folders whose names control load order (starting with `!`, `_`, `~` or `zz`) are left alone unless you tick them.
- **Duplicates keep the best copy**: highest version in the name, then newest date. Partial overlaps (like a merged CC file) are never ticked for you.
- The only permanent deletes are **Empty Set Aside**, **Delete all mods** and **Clear game cache**, and each asks first.
- **Delete all mods** needs you to type `DELETE` and cannot be undone.
- **Clear game cache** deletes cache files for good. That's safe, because the game rebuilds them.
- **Downloads are screened.** Hearthkeep blocks downloads that contain programs, or that are only a text file (a known malware trick). It holds back CC that comes with a script file, since that's how most Sims malware spreads.
- **It won't move mods while The Sims 4 is running.** You can turn this off in Settings.
- Hearthkeep is not a virus scanner. Keep [ModGuard](https://www.curseforge.com/sims4/mods/modguard-mod-malware-protection) installed.

---

## Honest limits

- **No tool can prove a mod is broken.** Hearthkeep flags likely suspects: mods named in error logs, script mods older than the patch, damaged files, missing requirements. Check the [EA broken mods list](https://forums.ea.com/discussions/the-sims-4-mods-and-custom-content-en/mod--cc-issues-start-here/5035292) to confirm.
- **Pack and mod requirements are set by you.** Creators list them on their download pages; they aren't stored inside the files. Tag them once and Hearthkeep warns you from then on.
- **Update checks read download pages.** Patron-only Patreon posts can't be read. CurseForge needs your own free API key (Settings, Updates).
- **Pack names:** expansion and game packs are named. Newer kits show their folder code (like `SP46`) until named in `app/packs.json`.
- `.rar` and `.7z` files need unzipping by hand.

---

## Files Hearthkeep keeps

All in `Documents/Hearthkeep`, in normal visible folders so you can open and edit them:

| File or folder | What's in it |
|---|---|
| `settings.json` | Your settings |
| `state.json` | Your tags, notes, statuses, requirements and watched links |
| `journal.json` | History, for Undo |
| `Set Aside/` | Anything Hearthkeep took out of Mods |
| `Paused Mods/` | Mods you switched off |
| `Removed Mods/` | Everything from "Remove all mods" |
| `Backups/` | Your backup zips |
| `Pictures/` | Pictures you added to your CC |
| `Processed Downloads/` | Zips that were already unpacked |

---

## Two Sims 4 folders?

Some PCs end up with one Sims 4 folder in `Documents` and another in `OneDrive\Documents`. The game only uses one of them: the one with your saves. If Hearthkeep is pointed at the other one, mods you place never show up in game. Checkup warns you when this happens and switches with one click. Then use **Tidy Up, Bring mods over from another folder** to move your mods across.

## If it won't start

- **"Windows protected your PC":** click **More info**, then **Run anyway**. This shows for new apps that aren't signed with a paid certificate.
- **It opens in an Edge window instead of its own:** that's fine. Everything works the same.
- **An update broke something:** Hearthkeep goes back to the version that came with the installer on its own. You can also reinstall from the releases page; your mods and settings stay put.
- **Something else:** the details are in `Documents/Hearthkeep/hearthkeep.log`. Please attach it when you [report a problem](https://github.com/kbaughs/hearthkeep/issues).

---

## For developers

- Back end: plain Python standard library, in `app/`. Front end: plain HTML, CSS and JavaScript, in `ui/`. No build step.
- Run the tests: `python -m unittest discover tests`
- `app/registry.json` lists helper mods (injectors, libraries, safety mods) and how to spot them. `app/packs.json` lists pack names. Both can be edited, and the registry can be hosted online (Settings, Updates) so everyone gets updates without a new release.
- Run from the code: `python Hearthkeep.py` (or `Start Hearthkeep.bat`, which finds or installs Python). Add `--browser` to open in a browser window instead of pywebview.
- **How releases work.** `Hearthkeep.py` is the launcher that gets frozen into `Hearthkeep.exe`. The `app/` and `ui/` folders ship next to it as plain files, so an update only has to replace those. On start, the launcher loads the newest update in `%LOCALAPPDATA%\Hearthkeep\code` if it's newer than the built-in copy and hasn't failed before.
- **Making a release.** Set `APP_VERSION` in `app/config.py`, add a CHANGELOG section with the same number, then push a tag: `git tag v0.4.1 && git push origin v0.4.1`. GitHub Actions runs the tests and publishes the installer, the portable zip, the code update and `update.json`.
- **When an update needs a new .exe** (a new library, or a standard library module the launcher doesn't include yet): add the import to `hk_deps.py` and raise `LAUNCHER_VERSION` in `Hearthkeep.py`. Players on older launchers are then told to download the new installer instead of getting a code update they can't run.
- `build_windows.bat` builds the .exe on your own PC.

## License

MIT. See [LICENSE](LICENSE). Hearthkeep is a fan-made tool and isn't made by or connected to Electronic Arts or Maxis.
