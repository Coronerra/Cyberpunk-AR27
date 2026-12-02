# Installing Cyberpunk AR27

Cyberpunk AR27 turns a video of a person into **replacements for Cyberpunk 2077's own animations** (for V and the
game's other body types). It is an add-on to **AR27** and uses AR27's models, so you install AR27 first and the
big downloads (about 6 GB) happen only once.

## What you need
- **AR27 installed and working** (its `install.bat` finished, including the three free sign-ups: SMPL, MANO,
  SAM 3D Body). Cyberpunk AR27 uses the same models and the same Python.
- **Cyberpunk 2077** (Steam, GOG or Epic). Tested with game version 2.5.
- An NVIDIA RTX GPU with **12 GB or more** of graphics memory (same as AR27).
- About **3 GB** free on the drive with your AR27 folder.

## Install (about 5 minutes)
1. Unpack `Cyberpunk_AR27_<version>.zip` into the folder **that contains** your AR27 folder, so its `AR27\`
   folder merges with yours. (Or open the zip, go into `AR27\`, and copy everything into your AR27 folder.)
   Afterwards your AR27 folder has `install_cyberpunk.bat` and a `cyberpunk\` folder next to AR27's own files.
   (If you end up with `AR27\AR27\`, you unpacked one level too deep: move the inner files up into the outer AR27 folder.)
   The installer refuses to run anywhere that is not an AR27 folder (it must contain `venv-fab`), and writes nothing in that case.
2. Double-click **`install_cyberpunk.bat`**. It downloads two tools into your AR27 folder, from their official
   sites, and checks them:
   - WolvenKit CLI 10.0.0-beta.1 (45 MB; reads and writes Cyberpunk's animation files), and
   - Microsoft .NET SDK 10.0.404 (304 MB; runs WolvenKit's import step). Nothing is installed system-wide.
3. Start **Cyberpunk AR27** with its shortcut (in your AR27 folder, or on your desktop if you said yes). It finds
   your game by itself; if not, use **Game...**.

`install_cyberpunk.bat -CheckOnly` checks everything and changes nothing. Running it again is safe: finished steps
are skipped.

## Using it (short version; the full guide is cyberpunk\MANUAL.md)
1. Pick a video (static camera, whole body in view, good light) and an output folder (short path, e.g.
   `D:\CP_mods`).
2. Tick the body types, and choose which game animation to replace.
3. **Process video**. Check it with **3D preview...**, fine-tune in the **Studio** tab, **Make again**.
4. Copy the `.archive` from `<output>\<mod name>\archive\pc\mod\` into
   `<Cyberpunk 2077>\archive\pc\mod\` (or install the zip with Vortex / MO2). Delete it to undo.

## If something goes wrong
- "Windows refused to start ...": antivirus is scanning a newly installed program. Wait a minute, try again.
- WolvenKit's "Long path support is disabled": harmless. Keep your output folder path short.
- Send `install_cyberpunk_log.txt` (in your AR27 folder) and `cp77ar27_log.txt` (in the mod folder) with any report.

## Credits and licence
Cyberpunk AR27 is part of Coronerra's Animation Revolution (AR27), by **That Guy (Coronerra)**. Licence: Apache-2.0 (`LICENSE`, `NOTICE`). Anyone who shares this software, or a modified version of it, must keep the `NOTICE` file and **credit That Guy (Coronerra) as the original author of Coronerra's Animation Revolution (AR27) somewhere people will see it**: the README, the mod page, or the in-app credits. Keeping `NOTICE` in the source is required and is not a substitute for that public credit.

Third-party parts keep their own licences and are not part of this licence: FAB / FAH (code Apache-2.0; model weights research and non-commercial use only), SMPL, MANO and SAM 3D Body (accepted by you at sign-up), WolvenKit CLI (GPL-3.0, downloaded from its official release and run as a separate program) and Microsoft's .NET SDK (MIT). Cyberpunk 2077 files are CD PROJEKT RED's, read from your own game and never shipped with this tool.

Not for adult content. Free, non-commercial: the body-tracking model weights are licensed for research and
non-commercial use only. You need the rights to the videos you use.
Teen and child body types are for the game's own everyday idles only; the tool refuses adult or romantic animations.
