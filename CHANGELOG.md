# Changelog

Every change to Hearthkeep, newest first.

## 0.5.1 (December 15, 2026)

### New
- **Color Sliders is now a helper mod** on the Updates page, with an Update button. It hooks into the game engine, so it usually breaks when the game updates and Sims turn red and white with question marks. Update it after every patch.
- **Select many in Arrivals.** Tick downloads (or Select all), then Place selected or Set aside selected. Downloads that aren't ready stay put for you to look at.
- **Tick all and Untick all in Duplicates,** for the whole list and for each section (exact copies, older versions and so on).

### Fixed
- Color Sliders' `tyjokr_ColorSliders.dll` was treated as unsafe. Checkup listed it as a possibly unsafe file, and a Color Sliders download was blocked in Arrivals. That one file, by exact name, is now allowed and placed beside its script. Every other .dll is still blocked.
- Loose script mods in your downloads folder now arrive as one item with the files that share their name (packages, settings, Color Sliders' .dll), so they're placed together in the same folder.
- For identical copies, Duplicates now keeps the one in its proper folder without "copy" in its name, and sets aside the stray copy. It used to keep whichever was newer, even if that was a "copy" sitting in Unsorted.

## 0.5.0 (December 15, 2026)

### New
- **Quick backups from Home.** A Back up now button on Home keeps one copy of your Mods folder up to date. The first backup copies everything; after that only new and changed mods are copied, so it takes seconds. Mods you remove aren't lost: they move into the backup's "Removed from Mods" folder. Home tells you when your mods have changed since the last backup, so you can back up before you play.
  - Backups go to `C:\Users\<you>\Hearthkeep Backups` by default, outside OneDrive, so they aren't uploaded to the cloud. Change the folder, or add your saves and Tray, in **Settings, Quick backups**.
  - The full zip backup in Troubleshoot is still there for snapshots, but zips of a large Mods folder are big. Keep only the ones you need.
- **Recently added** in Collection. See what arrived in the last day, 3 days, week or month, newest first, with the time each one came in. Search and tags work in this view too, and so does multi-select. Each mod's details now show when it was added.
- **Quarantine**, a holding area for testing. Select mods (or open one) and choose Quarantine to switch them off. They're listed under Collection, Quarantine, separate from Paused. **Bring back half** helps you find a broken mod quickly: bring back half, play, and keep halving until one is left. Bring back all, or one at a time, whenever you like.
- **Update helper mods from the Updates page.** Press Update (or Get it) on XML Injector, MC Command Center, Better Exceptions, Lot 51 Core and the others. Hearthkeep opens the official page; when your download lands, it puts the new version in, moves the old one to Set Aside and marks it updated. This works even if automatic placing is off. If the download looks unusual, it waits for you in Arrivals instead.

### Fixed
- Career and aspiration mods that include work uniforms were sorted into CAS (Clothing or Shoes) because of the outfit pieces inside. They now go to Gameplay. To move ones already placed, run Tidy Up, Organize with "Also re-sort Hearthkeep's own folders" ticked.

## 0.4.2 (December 6, 2026)

### New
- **Delete a mod** without going to the folder yourself. It's in three places: the mod's details (next to Pause), the bar that appears when you tick several mods in Collection, and next to each file in a Checkup warning. Deleted mods go to Set Aside, out of the game's reach, and one Undo in History puts them back. They're only gone for good when you empty Set Aside in Tidy Up.
  - From Collection, deleting a script mod takes the package and settings files that came with it, the same way Pause does.
  - From Checkup, only the exact file listed goes, so deleting a stray copy never takes a whole script mod with it.

## 0.4.1 (December 6, 2026)

### Fixed
- **Hearthkeep.exe closed right away without opening.** The launcher gave the window a PNG picture as its icon, and on Windows the window helper only accepts .ico files, so it crashed before it could show anything. If you installed 0.4.0, download and run **Hearthkeep-Setup-0.4.1.exe**; it installs over the old one and your mods and settings stay as they are.
- If the window ever closes without loading, Hearthkeep now opens in an Edge window instead of disappearing.
- Hard crashes are now written to `Documents/Hearthkeep/hearthkeep-console.log`, so problems like this one can be found quickly.

## 0.4.0 (December 6, 2026)

### New
- **Hearthkeep is now a real Windows app.** Download `Hearthkeep-Setup-0.4.0.exe` from the GitHub releases page and run it. No Python, no .bat file, no admin password. It adds Hearthkeep to the Start menu (and the desktop if you like).
- **It updates itself.** When a new version is out, Home shows a banner. Press **Update now**, then **Restart**. Only the changed code downloads (about 1 MB). Each download is checked against a fingerprint published with the release before it's used, and if an update ever fails to start, Hearthkeep quietly goes back to the version that worked. You can check by hand or turn this off in **Settings, About Hearthkeep**.
- **Select many mods at once** (Collection). Tick mods, or "Select all" for everything the current filter shows, then mark them as updated, add or remove tags, set the packs or mods they need, move them, keep them, or pause them, all in one go.
- **Keep (mark as safe).** Checkup has **Mark safe** on each file and **Mark all safe** on each warning. That hides the file from that one check. To hide a mod from every warning, tick **Keep** in its details, or use Keep on a selection in Collection. **See what's hidden** in Checkup lists everything you've kept, with **Show again**.
- **Move to…** any folder from a mod's details or a selection, with the option to always send that creator (or files with that name) there from now on.
- **Sorting rules** (Settings, Sorting). Your own rules for where a creator's files or matching names go. They come before Hearthkeep's guesses.
- **Finer CAS folders.** CAS is split into Hair, Makeup, Skin, Accessories, Shoes, Clothing and Sliders & Presets, each with creator folders inside. You can turn this off or rename them in Settings.
- **Re-sort Hearthkeep's own folders** (Tidy Up, Organize). Tick "Also re-sort Hearthkeep's own folders" to move mods that were placed by older versions into the new layout, with a preview first.

### Better sorting
- Gameplay mods that include a few animations no longer land in Poses. Poses need to be mostly animations.
- Names are matched by whole words, so "Blush_N73_Purpose" is no longer treated as a pose because it contains "pose".
- Sliders, presets, wall paneling and roofing now go to the right place instead of Unsorted.
- "Non default" and "Default height" files are no longer treated as overrides.
- Creator folders are found from more places: names like `[Creator]`, `Creator - item`, the creator name stored inside CAS files, and folders you already have. Fewer files end up without a creator folder.

### For people building Hearthkeep
- Releases are built by GitHub: push a tag like `v0.4.0` and the installer, the portable zip and the small update are made and published.
- Tests run on Windows and Linux on every change.

## 0.3.2 (November 30, 2026)

### Fixed
- **CC variants named V1, V2, V3 were set aside as "older versions."** Many creators use those letters for different designs (Pralinesims' Vista Earrings V1 to V5, GegeSims' Soraia Hair V2 and V3, SOHO Pilaster Short and Tall V2). Hearthkeep went by the names, so each new design set the last one aside. It now looks inside the files: a download only replaces a mod when they hold the same CAS parts or objects (for CC) or mostly the same tuning (for gameplay mods) or the same Python modules (for script mods). Different designs sit side by side. The same check now applies to Tidy Up's "Older versions" and Checkup's old-version warning.
- When a new file has the same name as a different mod already in Mods, Hearthkeep keeps both instead of replacing one.
- Checkup no longer offers to bring mods *out of* the folder the game uses while Hearthkeep is pointed at the wrong one.

### New
- **Two Sims 4 folders warning.** Some PCs have a Sims 4 folder in Documents and another in OneDrive\Documents. Checkup now spots when Hearthkeep is using a folder with no saves while another one has them, explains it, and switches with one click.
- **Bring mods over from another folder** (Tidy Up): moves every mod from another Mods folder into yours, sorted the usual way, with a preview first. Script mods keep their packages and settings files with them. Identical copies stay where they are. One Undo reverses it. Checkup suggests it when it finds mods in another Sims 4 folder.
- **Look through Set Aside** (Tidy Up): lists what's in Set Aside, checks each file against your Mods folder, and ticks the ones that look like they were set aside by mistake. "Put back into Mods" sorts them back in. Genuine older versions and downloads you rejected yourself aren't ticked.

## 0.3.1 (November 24, 2026)

### Fixed
- **Start Hearthkeep.bat did nothing when Python wasn't installed.** Windows' built-in "python" shortcut only points to the Microsoft Store, so the launcher ran it, got nothing back, and the window closed. The launcher now tells a real Python apart from that shortcut, explains what's missing, and offers to install Python 3.12 for you (or opens python.org). It never closes without telling you why.
- If the built-in window can't start, Hearthkeep now opens in an Edge window instead of stopping.
- Errors are saved to `Documents/Hearthkeep/hearthkeep.log`.

## 0.3.0 (November 24, 2026)

### New
- **Tidy Up page** for players who already have a big Mods folder.
  - **Organize my Mods folder**: Hearthkeep makes a plan first, grouped by the folders already in Mods, and shows where every file would go. Tick or untick each folder, then press Organize. Script mods (with the files that belong to them) go to Script Mods; CC goes to CAS, Build Buy and the rest, by creator; tray files go to Tray; readmes and clutter are set aside. Folders left empty are removed. One Undo in History puts everything back.
  - Folders Hearthkeep already manages are left alone. Folders whose names suggest load order (starting with `!`, `_`, `~` or `zz`) are left unticked, because moving them can change which override wins.
  - If two mods would end up with the same file name, Hearthkeep renames the package. It never renames a mod's settings file; that mod stays where it is instead.
  - **Duplicates**: finds exact copies (even under different names), older versions of the same mod, and the same CC item saved as two different files (by reading the item IDs inside each package). The best copy is kept: highest version number in the name, then newest date, then the name without "Copy" or "(2)". Older copies are set aside.
  - Files that hold only part of what another file holds (often a merged CC file) are shown as overlaps to check, and never ticked. Unusually large groups are not ticked either.
  - **Empty Set Aside**: permanently deletes what's waiting in Set Aside, after you confirm.
- Home suggests Tidy Up when 10 or more mods are sitting loose in Mods.
- The welcome setup mentions Tidy Up to players who already have mods.

### Changed
- Checkup's "Exact duplicate files" and "Older versions" now open Tidy Up, where you can review every copy before anything moves.

### Fixed
- The bookshelf on Home no longer runs past its edge when you have many kinds of mods.

## 0.2.0 (November 24, 2026)

### New
- **Welcome setup** on first launch: find or create the Mods folder, choose which downloads folders to watch, check your packs, pick a theme. You can run it again from Settings.
- **Troubleshoot page** with:
  - **Scan for broken mods**: damaged files, mods named in the game's error logs, script mods older than the patch, mods missing something they need, script mods too deep to load, and duplicate versions. Each group has a one-click fix.
  - **Back up**: choose Mods, Tray and Saves each time; saved as a zip in `Documents/Hearthkeep/Backups`, with a progress bar.
  - **Clear game cache**: deletes `localthumbcache.package` and the cache folders, which the game rebuilds.
  - **Create Mods folder**: makes Mods, a standard Resource.cfg, the Script Mods folder and Tray. Also repairs anything missing.
  - **Remove all mods**: moves everything into `Documents/Hearthkeep/Removed Mods`. Can be undone.
  - **Delete all mods**: permanent; you have to type DELETE.
  - **Game error logs**: reads lastException files and names the mods inside them.
- **Packs**: Hearthkeep finds the packs installed in your game folder, or you can tick them by hand.
- **Requirement flags**: mark a mod as needing a pack or another mod. Hearthkeep warns you in Collection, Checkup and the broken mods scan when you don't have it.
- **Tags**: tag any mod (CAS, Hair, Furniture, Build, Buy, Homes and more, or your own). Mods also get automatic tags by type. Filter Collection by tag.
- **Pictures**: add your own picture to any mod or CC. Pictures show in Collection.
- **Dark mode**, plus light and "match my computer". Toggle from the sidebar.
- **More settings**: text size, start page, show or hide the bookshelf, reduce motion, check for updates when the app opens, don't move mods while the game runs, game install folder.
- **More than one downloads folder** can be watched at once.

### Changed
- **Script mods now go in one shared `Mods/Script Mods` folder** instead of one folder per mod. The folder name can be changed in Settings.
- Settings files (`.cfg`, `.ini`, `.json`) that come with a script mod are placed with it, and are no longer flagged as junk.
- Notes, tags and links now stay with a mod when Hearthkeep moves it or replaces it with a newer version. Replaced mods are marked "Updated".
- Pausing a script mod also pauses the files it was installed with.
- "Script mods are too deep" now moves them into the Script Mods folder.
- Hearthkeep won't move mods while The Sims 4 is running.

### Fixed
- Placing a download no longer fails on Windows because a zip was still open.
- Mod settings files like `mc_settings.cfg` are no longer offered for "Set aside".

## 0.1.0 (November 24, 2026)

First version.
- Arrivals: watches Downloads, unzips, tells script mods from packages, sorts packages by what's inside them (CAS, Build Buy, gameplay, poses, overrides), sends tray files to Tray, replaces older versions.
- Download screening: blocks programs and text-only downloads; holds CC that ships with a script.
- Checkup: script and package depth, duplicates, old versions, archives, tray files and junk in Mods, nested Mods folders, empty folders, damaged files, OneDrive, missing Resource.cfg.
- Helper mod detection for XML Injector and Lot 51 Core Library (reads inside files), plus name-based detection for others.
- Patch awareness: reads the game version and flags script mods older than the patch; pause all script mods in one click.
- Update watching for CurseForge (with your API key), Patreon, Mod The Sims and creator pages.
- Collection with statuses, notes and download links; Pause and Turn back on.
- History with Undo. Nothing is ever deleted.
