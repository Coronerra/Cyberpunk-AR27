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

## See it in action
<p align="center">
  <a href="https://youtu.be/iPU4XK0stEA" title="Watch on YouTube">
    <img src="https://img.youtube.com/vi/iPU4XK0stEA/maxresdefault.jpg" alt="Cyberpunk AR27 comparison: original video and in game, side by side" width="85%">
  </a>
  <br>
  <sub><b>▶ Watch on YouTube:</b> a workout clip converted by Cyberpunk AR27, side by side. Original video · in game.</sub>
</p>

## Also play Skyrim?

[AR27 for Skyrim](https://github.com/Coronerra/AR27) is the Skyrim version. If you play both, drop the files into the same AR27 folder. They share the tracking models and Python, so the big downloads happen once and a second copy doesn't bloat your hard drive. Forks and new game versions are welcome to use the same technique: one folder, shared resources, to save end users' drives.

## Why Skyrim and Cyberpunk?

I started with Skyrim and had to fight with Grok and Claude, who thought it might not be possible. Then I had to hold Claude's hand building it. I've been working in SkyrimNet's Discord and saw we work with the Cyberpunk version as well. So I tested my theory on Cyberpunk and I was right. This can be applied to any skeleton-driven game.

## What does the future hold?

Whatever you can imagine. We're modders. We find a way. Create plugins for these to give them more or new options. Create AR27s for other games and share resources between versions so they don't bloat drives. Use it to develop your own game. Make movies... no more blue tracking dots needed. The future is now only limited to your own creativity and ingenuity.

Join the revolution in the [SkyrimNet Discord](https://discord.gg/gHHS7HpJS9).

## Credits and licence
Cyberpunk AR27 is part of Coronerra's Animation Revolution (AR27), by **That Guy (Coronerra)**. Licence: Apache-2.0 (`LICENSE`, `NOTICE`). Anyone who shares this software, or a modified version of it, must keep the `NOTICE` file and **credit That Guy (Coronerra) as the original author of Coronerra's Animation Revolution (AR27) somewhere people will see it**: the README, the mod page, or the in-app credits. Keeping `NOTICE` in the source is required and is not a substitute for that public credit.

Third-party parts keep their own licences and are not part of this licence: FAB / FAH (code Apache-2.0; model weights research and non-commercial use only), SMPL, MANO and SAM 3D Body (accepted by you at sign-up), WolvenKit CLI (GPL-3.0, downloaded from its official release and run as a separate program) and Microsoft's .NET SDK (MIT). Cyberpunk 2077 files are CD PROJEKT RED's, read from your own game and never shipped with this tool.

Not for adult content. Free and non-commercial: the tracking model weights are licensed for research and non-commercial use only, so do not sell or paywall mods made with this tool. You need the rights to the videos you use.

Teen and child body types are there for the game's own everyday idles only (the tool refuses adult or romantic animations).

---

<details>
<summary><b>📜 Sit around, kids, as I tell you a story...</b></summary>

Back when I was young, 2009, the community was so greedy they wanted everyone to use their mods and no one else's, with custom skeletons that overwrote each other's and forced modders to choose. Well, I was greedy and wanted them ALL! But I also wanted unity, for everyone to work together. So when I introduced the western world to the first [BBB](https://www.nexusmods.com/oblivion/mods/28235) system and breast bones, I made the [MAXIMUM COMPATIBILITY SKELETON](https://www.nexusmods.com/oblivion/mods/27945).

Ever wonder why the XP32 folder is named "XP32 **Maximum** Skeleton Special Extended"? Yeah, he did that. My fingerprints are in all your systems. Love you, XP32! Thank you for taking that on in my absence.

I then taught myself how to use Blender and animate, and HATED it. I didn't have time with little ones in my life, so I decided it was better to teach others and made the [tutorial on how to animate](https://www.nexusmods.com/oblivion/mods/28326). Then I made the [tutorial on how to transfer bone weights](https://www.nexusmods.com/oblivion/mods/28372).

Those who learned from my tutorials perfected it and taught others, and so forth. This led to an animation revolution in 2010 where there were too many animations.

I mostly stayed hidden in the shadows after that, helping other modders beta test and giving them tweaks. But now... now it is time to start another revolution.

**SO LET THE 2027 REVOLUTION BEGIN!!!**

</details>
