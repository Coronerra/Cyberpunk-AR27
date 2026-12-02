# Cyberpunk AR27

**Coronerra's Animation Revolution for Cyberpunk 2077.** Turn a video of a person into a mod that replaces one
of Cyberpunk 2077's own animations: for V (male and female) and the game's other body types (big men like
Jackie, massive, fat, small, teens, children).

- Stock animation replacers only: nothing new is added to the game.
- Video -> body and finger tracking (FAB / FAH) -> fitted to the game's skeleton -> the game's own animation
  file, rebuilt with WolvenKit -> a ready `.archive` mod (+ zip for Vortex / MO2).
- A window with a **3D preview** and a bone-by-bone **Studio**, and a command line on the same engine.
- An add-on to **AR27**: shares its models, so nothing big is downloaded twice.

Status: **alpha (0.0.1)**. Tested in game on V's inventory idles (male and female). See `MANUAL.md` for how to use
it and `README_CYBERPUNK_AR27.md` (in the AR27 folder) for how to install it.

## Credits and licence
Cyberpunk AR27 is part of Coronerra's Animation Revolution (AR27), by **That Guy (Coronerra)**. Licence: Apache-2.0 (`LICENSE`, `NOTICE`). Anyone who shares this software, or a modified version of it, must keep the `NOTICE` file and **credit That Guy (Coronerra) as the original author of Coronerra's Animation Revolution (AR27) somewhere people will see it**: the README, the mod page, or the in-app credits. Keeping `NOTICE` in the source is required and is not a substitute for that public credit.

Third-party parts keep their own licences and are not part of this licence: FAB / FAH (code Apache-2.0; model weights research and non-commercial use only), SMPL, MANO and SAM 3D Body (accepted by you at sign-up), WolvenKit CLI (GPL-3.0, downloaded from its official release and run as a separate program) and Microsoft's .NET SDK (MIT). Cyberpunk 2077 files are CD PROJEKT RED's, read from your own game and never shipped with this tool.

Not for adult content. Free and non-commercial: the tracking model weights are licensed for research and non-commercial use only, so do not sell or paywall mods made with this tool. You need the rights to the videos you use.

Teen and child body types are there for the game's own everyday idles only (the tool refuses adult or romantic animations).

