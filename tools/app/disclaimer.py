"""The disclaimer behind Cyberpunk AR27's WARNING button. Copied from AR27 (Coronerra, 2026-11-30), with the
Skyrim-specific lines changed for Cyberpunk 2077 (2026-12-02).
CONTENT is a list of (style, text) parts; style: h1, h2, p, b (bold paragraph), link (text, url), bullet,
rich (a bullet made of plain strings and (text, url) links), richp (the same as a paragraph).
Nexus Mods links to its Cyberpunk 2077 page.
Every source link was checked to exist and to say what its line says (2026-11-30)."""

TITLE = "Disclaimer and warning"
NEXUS_NAME, NEXUS = "Nexus Mods", "https://www.nexusmods.com/games/cyberpunk2077"
DWEMER_NAME, DWEMER = "Dwemer Mods", "https://dwemermods.com/"

CONTENT = [
    ("h2", "Credits"),
    ("p", "Cyberpunk AR27 is by That Guy (Coronerra), part of Coronerra's Animation Revolution (AR27). Apache License 2.0: "
          "anyone who shares it, or a changed version, must keep the NOTICE file and credit That Guy (Coronerra) "
          "where people will see it (README, mod page or in-app credits). Body and hand tracking: FAB and FAH by "
          "Noah Cao et al. (model weights research / non-commercial only). SMPL, MANO and SAM 3D Body have their own "
          "licences and are downloaded by you. Animation files are read and rebuilt with WolvenKit (GPL-3.0). "
          "Stock animation replacers only; not for adult content."),
    ("h2", "Disclaimer"),
    ("p", "Cyberpunk AR27 (part of AR27) is free, open-source software, provided as is, without warranty of any kind (Apache License 2.0). "
          "Coronerra is not liable for any misuse of AR27 or of the animations made with it, or for any damage to "
          "a computer that is not adequate to run it. AR27 needs an NVIDIA RTX GPU (CUDA) with at least 12 GB of "
          "GPU memory: a 6-second, two-person clip used 10.1 GB on our test PC."),
    ("p", "Beyond that, this is a public service announcement:"),
    ("h1", "DON'T GET SCAMMED!"),
    ("bullet", "Mods and tools should be free."),
    ("rich", ["Never download a mod that contains a .dll or .exe from a site that doesn't check them. ",
              (NEXUS_NAME, NEXUS), " scans every upload before anyone can download it, and ", (DWEMER_NAME, DWEMER),
              " automatically flags uploaded DLLs and asks the author for the source code (we had to provide ours). "
              "Even scanning isn't perfect (see the Schedule I case below), so stay careful everywhere."]),
    ("bullet", "Cyberpunk's RED4ext and Cyber Engine Tweaks plugins are .dll files: real programs that run with "
               "your user rights. A malicious one "
               "can do anything from damaging your system to stealing your passwords, accounts, identity and money. "
               "Antivirus programs often miss malware hidden inside a mod's DLL."),
    ("bullet", "The world of AI is here: making convincing malware is easier than ever, and AI tools themselves "
               "have been used to spread it (see the ComfyUI case below)."),
    ("rich", ["Keep supporting your favourite artists and mod authors on Patreon, such as ",
              ("Min (SkyrimNet)", "https://www.patreon.com/cw/SkyrimNet"), ", ",
              ("Vektor (Nolvus)", "https://www.patreon.com/cw/nolvus"), ", ",
              ("VersuchDrei (OStim)", "https://www.patreon.com/cw/VersuchDrei"), ", ",
              ("Nether (Nether's Follower Framework)", "https://www.patreon.com/cw/nethermods"), ", ",
              ("Gunslicer (animations)", "https://www.patreon.com/cw/Gunslicer/"),
              " and many more. But never install a Patreon or LoversLab download that contains .dll files or "
              "compiled programs. Get those only from sites that scan or audit them."]),
    ("b", "You have been warned, and happy modding!"),
    ("richp", ["A note to LoversLab: if the new kid on the block, ", (DWEMER_NAME, DWEMER), ", can require source "
               "code for DLLs, so can you. Without it you are falling behind and putting your community at risk."]),
    ("richp", ["To LoversLab modders whose mods don't meet the British laws that ", (NEXUS_NAME, NEXUS),
               " rightfully upholds: I recommend you move to ", (DWEMER_NAME, DWEMER), ". Everyone else: move to ",
               (NEXUS_NAME, NEXUS), ", for your own safety."]),
    ("p", "About AR27 itself: it is open source (Python you can read), and the programs its installer downloads "
          "come from their official releases, with their checksums verified."),
    ("h2", "Proof: real malware hidden in game mods"),
    ("link", ("Schedule I, 2025: a popular mod on Nexus Mods was sold to a new owner, who uploaded a trojan "
              "(KitGuru)", "https://www.kitguru.net/gaming/matthew-wilson/malware-discovered-in-two-popular-schedule-1-mods/")),
    ("link", ("Minecraft, 2023: 'Fractureiser', a password and crypto stealer pushed into popular mods through "
              "hacked mod-author accounts (BleepingComputer)",
              "https://www.bleepingcomputer.com/news/security/new-fractureiser-malware-used-curseforge-minecraft-mods-to-infect-windows-linux/")),
    ("link", ("Fractureiser: the community investigation, with how to check your PC",
              "https://github.com/fractureiser-investigation/fractureiser")),
    ("link", ("Minecraft: infected mods drop a DLL info-stealer, 'hook.dll' (Bitdefender Labs)",
              "https://www.bitdefender.com/en-us/blog/labs/infected-minecraft-mods-lead-to-multi-stage-multi-platform-infostealer-malware")),
    ("link", ("Disney, 2024: a data breach traced to an employee's malicious game mod download (The Drive)",
              "https://www.thedrive.com/news/culture/hackers-exploited-a-pc-driving-sim-to-pull-off-massive-disney-data-breach")),
    ("link", ("NullBulge: the group behind it poisoned a BeamNG mod and a ComfyUI AI extension (SentinelOne Labs)",
              "https://www.sentinelone.com/labs/nullbulge-threat-actor-masquerades-as-hacktivist-group-rebelling-against-ai/")),
    ("link", ("The Sims 4, 2024: an info-stealer spread through hijacked mod pages (F-Secure)",
              "https://www.f-secure.com/en/articles/malicious-mods-the-sims-4-infostealer-threatens-gamers-security")),
    ("link", ("Cities: Skylines II: a popular mod updated with an unauthorised, malicious .dll (Neowin)",
              "https://www.neowin.net/news/paradox-warns-a-popular-cities-skylines-ii-mod-may-have-spread-malware/")),
    ("link", ("How Nexus Mods scans every upload (Nexus Mods help)",
              "https://help.nexusmods.com/article/128-anti-virus-false-positives")),
]


def as_markdown():
    """The same content as Markdown (for the manual / GitHub)."""
    out = []
    for style, v in CONTENT:
        if style == "h1":
            out.append(f"### {v}")
        elif style == "h2":
            out.append(f"#### {v}")
        elif style == "b":
            out.append(f"**{v}**")
        elif style == "bullet":
            out.append(f"- {v}")
        elif style == "link":
            out.append(f"- [{v[0]}]({v[1]})")
        elif style in ("rich", "richp"):
            out.append(("- " if style == "rich" else "") + "".join(
                x if isinstance(x, str) else f"[{x[0]}]({x[1]})" for x in v))
        else:
            out.append(v)
    return "\n\n".join(out).replace("\n\n- ", "\n- ") + "\n"
