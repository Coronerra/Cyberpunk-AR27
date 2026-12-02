# Cyberpunk AR27: user manual (0.0.1, alpha)

## 1. Start
Double-click **Cyberpunk AR27** (shortcut in your AR27 folder, or on your desktop). Drag a video onto
`Cyberpunk AR27.bat` to open the window with that video.

The window: the **WARNING** button (please read it once), the **Animation** and **Studio** tabs, **Who to convert**
(right: your video, with a box around each person), **This PC** (graphics memory, load, RAM), and the log.

## 2. Animation tab
**1. Video and output**: your video, an output folder (short path, e.g. `D:\CP_mods`), and a mod name (blank = from
the video's name).

**2. Which game animation to replace**
- **Body types**: every animation in Cyberpunk is made for one body type, so you tick the ones you want:
  Male V / average men, Female V / average women, Big men (Jackie, ...), Massive men, Fat men, Small men,
  Big women, Fat women, Small women, Teen boys, Teen girls, Children (boys), Children (girls). Each ticked type
  gets its own file, fitted to that body's proportions. (A replacer for average men does not change Jackie: he
  uses the big-men files.)
- **Replace**:
  - *V in the Inventory: standing (no weapon)*, *fists equipped*, or *both*: V in the Inventory / character
    screen. Only V's two bodies have these; other ticked types are skipped (the window says so).
  - *Other game animation...*: any animation file in the game. One line per ticked body type: **Find** searches
    the game (it suggests that body type's folder, e.g. `male_big`; the first search reads all the game's
    archives and takes a minute or two), **List** shows the clips inside the file; tick one or more (Ctrl-click).
    If a file belongs to a different body type than the line it's on, Cyberpunk AR27 stops and says so.
- **Animation name**, **Trim** (seconds; 0 = the whole video).

**3. Options** (hover for help): fingers, hand orientation, hand-to-head fix (salutes), stay in place (an idle
must not wander), keep jumps, preview video, also export a `.glb` (for Blender / WolvenKit), make a zip, and
**Loop blend** (seconds over which the end eases back into the start, so a loop has no pop).

**4. Manual adjustment** (Men / Women; applies to every body type of that sex):
- *Shoulder height at rest*: raise it if shoulders look dropped or sloped, lower it if they look shrugged
  (0 = never lower than the game's own shoulder line).
- *Shoulder lift when arms go up*, *Max finger bend*.

**Process video**: about 2 minutes the first time (tracking); after that the tracking is reused and a re-run
takes 10-20 seconds. More than one person in the video: it stops and asks you to click one on the right, then
press Process video again.

## 3. 3D preview
**3D preview...** (next to Process video, and on the Studio tab) shows the result in 3D: drag to turn, right-drag
to move, wheel to zoom, Play / timeline, Front / Side / Back views, and a switch between the body types you made.
It needs one run first. The Studio sliders, Mirror, Use the Studio and Loop blend update it live: what you see is
what **Make again** exports. (Skeleton only for now; V's body meshes are planned.)

## 4. Studio tab
Bone-by-bone fine-tuning for the whole clip: X / Y / Z rotation (degrees, about V's own axes: X bends forward /
back, Y turns, Z leans sideways) for the spine, neck, head, shoulders, arms, hands, legs and feet, plus **Body
position** (cm). **Mirror left / right** copies a side you set to the other side. Tick **Use the Studio** and press
**Make again**.

## 5. Install the result
Your mod is in `<output>\<mod name>\`: `archive\pc\mod\CyberpunkAR27_<name>.archive`, a README, the preview video,
`job.json` and the log; and `<mod name>.zip` next to it.
- Copy the `.archive` into `<Cyberpunk 2077>\archive\pc\mod\` (make the `mod` folder if it isn't there), or install
  the zip with Vortex / MO2. Delete it to go back to the game's animation.
- Only one mod can replace the same game file. If two do, only one wins.
- To put the same motion on other animations later (a "test pack" you reassign), change **Replace** and press
  Process video again: the tracking is reused, so it takes seconds.

## 6. Command line
`venv-fab\Scripts\python.exe cyberpunk\tools\app\cp_cli.py --job <job.json>` runs a saved job (Save job... in the
window). Also `--video`, `--out`, `--target`, `--bodies man_base,woman_base,man_big`, `--person`,
`--set key=value`, `--list-clips <.anims path>`, `--find <text>`.

## 7. Good videos
Static camera, the whole body in view all the time, good light, fitted clothes, one person (or click the one you
want). A three-quarter view tracks better than exactly side-on.

## 8. Rules, credits and licence
- **Stock replacers only.** Cyberpunk AR27 replaces the game's own animations; nothing new is added. It is not for adult content, and it refuses animation files or clips whose names mark them as adult.
- **Teen and child body types** (Teen boys/girls, Children boys/girls) are for the game's own everyday animations only. They work only with files under `base\animations\`, and romantic or intimate animations are refused for them.
- **Free and non-commercial:** the FAB / FAH model weights are research and non-commercial only. Do not sell or paywall animations made with this tool. You need the rights to your videos and consent from the people in them.
- Cyberpunk AR27 is part of Coronerra's Animation Revolution (AR27), by **That Guy (Coronerra)**. Licence: Apache-2.0 (`LICENSE`, `NOTICE`). Anyone who shares this software, or a modified version of it, must keep the `NOTICE` file and **credit That Guy (Coronerra) as the original author of Coronerra's Animation Revolution (AR27) somewhere people will see it**: the README, the mod page, or the in-app credits. Keeping `NOTICE` in the source is required and is not a substitute for that public credit.
- Third-party parts keep their own licences and are not part of this licence: FAB / FAH (code Apache-2.0; model weights research and non-commercial use only), SMPL, MANO and SAM 3D Body (accepted by you at sign-up), WolvenKit CLI (GPL-3.0, downloaded from its official release and run as a separate program) and Microsoft's .NET SDK (MIT). Cyberpunk 2077 files are CD PROJEKT RED's, read from your own game and never shipped with this tool.
