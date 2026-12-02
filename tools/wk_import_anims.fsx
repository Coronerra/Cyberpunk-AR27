// Headless WolvenKit .anims import (glb -> existing .anims), with the game archives loaded so the rig is found.
// Runs as an F# script (dotnet fsi): no DLL of ours is built or written. Loads WolvenKit's own DLLs from the
// "-anims" CLI copy, whose appsettings.json sets GltfImportArgs.ImportFormat = Anims.
//
// Usage:
//   <dotnet-sdk>\dotnet.exe fsi tools\wk_import_anims.fsx <rawDir> <depotDir> <gameDir>   (env CP77AR27_WK_DIR = the WolvenKit CLI folder)
// <rawDir>   folder with <depot path>.anims.glb files (e.g. rawedit\base\animations\ui\female\ui_female.anims.glb)
// <depotDir> folder with the matching original .anims at the same depot paths (rebuilt in place)

open System
open System.IO
open System.Reflection

let wkDir =
    match Environment.GetEnvironmentVariable "CP77AR27_WK_DIR" with
    | null | "" ->
        eprintfn "CP77AR27_WK_DIR is not set (the folder with WolvenKit.CLI.exe). Cyberpunk AR27 sets it for you."
        exit 2
    | d -> d
let args = fsi.CommandLineArgs |> Array.skip 1
if args.Length < 3 then
    eprintfn "usage: wk_import_anims.fsx <rawDir> <depotDir> <gameDir>"
    exit 2
let rawDir, depotDir, gameDir = args.[0], args.[1], args.[2]

AppDomain.CurrentDomain.add_AssemblyResolve(ResolveEventHandler(fun _ e ->
    let p = Path.Combine(wkDir, AssemblyName(e.Name).Name + ".dll")
    if File.Exists p then Assembly.LoadFrom p else null))

let load name = Assembly.LoadFrom(Path.Combine(wkDir, name + ".dll"))
let asms = [ load "WolvenKit.Core"; load "WolvenKit.Common"; load "WolvenKit.RED4"; load "WolvenKit.Modkit"; load "WolvenKit.CLI" ]

let findType (name: string) =
    asms |> List.tryPick (fun a ->
        try a.GetTypes() |> Array.tryFind (fun t -> t.Name = name)
        with :? ReflectionTypeLoadException as ex -> ex.Types |> Array.tryFind (fun t -> not (isNull t) && t.Name = name))
    |> Option.defaultWith (fun () -> failwithf "type %s not found" name)

let allFlags = BindingFlags.Public ||| BindingFlags.NonPublic ||| BindingFlags.Static ||| BindingFlags.Instance

// Same start-up as WolvenKit.CLI Program.Main: Oodle, CLI mode, generic host.
let oodle = findType "Oodle"
let invokeDefaults (m: MethodInfo) target =
    m.Invoke(target, m.GetParameters() |> Array.map (fun p -> if p.HasDefaultValue then p.DefaultValue else null))
let oodleOk =
    oodle.GetMethods(allFlags) |> Array.filter (fun m -> m.Name = "Load") |> Array.minBy (fun m -> m.GetParameters().Length)
    |> fun m -> invokeDefaults m null :?> bool
printfn "Oodle loaded: %b" oodleOk
let iea = findType "ImportExportArgs"
iea.GetProperty("IsCLI", allFlags).SetValue(null, box true)

Directory.SetCurrentDirectory wkDir
let gh = findType "GenericHost"
let builder = gh.GetMethod("CreateHostBuilder", allFlags).Invoke(null, [| box ([||]: string[]) |])
let host = builder.GetType().GetMethod("Build").Invoke(builder, [||])
let services = host.GetType().GetProperty("Services").GetValue(host) :?> IServiceProvider

let archiveManager = services.GetService(findType "IArchiveManager")
let exe = FileInfo(Path.Combine(gameDir, "bin", "x64", "Cyberpunk2077.exe"))
archiveManager.GetType().GetMethods(allFlags)
|> Array.find (fun m -> m.Name = "LoadGameArchives" && m.GetParameters().Length >= 1 && m.GetParameters().[0].ParameterType = typeof<FileInfo>)
|> fun m ->
    let ps = m.GetParameters() |> Array.mapi (fun i p -> if i = 0 then box exe elif p.HasDefaultValue then p.DefaultValue else null)
    m.Invoke(archiveManager, ps) |> ignore
printfn "Game archives loaded from %s" gameDir

let cf = services.GetService(findType "ConsoleFunctions")
let task = cf.GetType().GetMethod("ImportTask", allFlags).Invoke(cf, [| box [| DirectoryInfo(rawDir) :> FileSystemInfo |]; box (DirectoryInfo depotDir); box true |])
let rc = (task :?> Threading.Tasks.Task<int>).Result
printfn "ImportTask exit code: %d" rc
exit rc
