# How iDLP works

```
 iDLP.shortcut                         idlp.py (the engine)
 menus, settings, saving files         installing, updating, downloading, progress
        │                                         ▲   │
        │  job.b64, settings.b64                  │   │
        └────────── a-Shell / Run Shell Script ───┘   │
        ▲                                             │
        └────────── result.b64, state.b64 ────────────┘
```

The two halves only share files in the iDLP folder. Each file is one line of base64-encoded JSON, so a URL or title can never break shell quoting. On iOS the engine ends by opening `shortcuts://run-shortcut?name=iDLP`, but that call carries no data. If it gets lost, the next run finds the result file.

## Repository

| Path | |
|---|---|
| `src/idlp.py` | The engine. One file, standard library only. Its `SETTINGS` table also defines the menus. |
| `src/mac.sh` | Runs the engine on macOS, and finds or installs Python |
| `scripts/shortcut.py` | A small compiler from Python to the Shortcuts file format |
| `scripts/build.py` | The shortcut itself, written with that compiler |
| `scripts/assets.py`, `scripts/preview.py` | Draw the icons, the banner and the terminal picture |
| `scripts/smoke.py` | Real downloads with the real tools |
| `tests/simulator.py` | Runs a compiled shortcut without the Shortcuts app |

## Build

You need Python 3.11 or newer and nothing else.

```sh
python3 -m unittest discover -s tests
python3 scripts/smoke.py
python3 scripts/build.py --repo you/iDLP --sign   # signing needs a Mac
```

`dist/iDLP.shortcut` is ready to import. It contains the engine for both platforms, so an unreleased build works on a phone too. On iOS the engine is unpacked again whenever it differs from the one in the shortcut, even if the version number is the same.

To add a setting, add a row to `SETTINGS` and use it in `ytdlp_args` or `gallery_args`. The menus and `docs/settings.md` follow with the next build.

The tests drive the compiled shortcut with scripted taps and run its shell commands for real in a temporary folder, with a fake yt-dlp. They cannot check how Apple's app draws or interprets an action, so import the signed shortcut and try it on a device before a release.

## Release

1. Set `repo` in `project.json` to your repository. The workflows use the repository they run in, so this only matters for local builds.
2. Update `VERSION` and `CHANGELOG.md`.
3. Push a tag such as `v1.0.0`.

The workflow tests, builds, signs and publishes. Signing did not work on GitHub's machine for v1.0.0. When that happens, the release stays a draft, and the job summary lists the three commands that finish it from your Mac.

## Problems this design avoids

These come from the [SW-DLT issue tracker](https://github.com/net00-1/SW-DLT/issues) and are worth keeping in mind when you change something.

| Problem in SW-DLT | What iDLP does |
|---|---|
| iOS 27.2: "There was a problem running the shortcut" at the last step (#144, #150, #152, #155) | Reads files with the native **Get File from Folder** action, not a-Shell's Get File |
| The YouTube app opens during a download, and a-Shell cannot return from the background (#134, #139, #151) | Renames the `globalThis.location` assignment in the solver script that caused it, and waits until a-Shell is in front before returning |
| "No module named yt_dlp" (#97, #141, #146, #147) | No virtual environment and no pip. Each package version has its own folder that is switched to only once complete |
| HTTP 403 and missing formats after updates (#129, #140, #150) | Installs exactly the `yt-dlp-ejs` version that yt-dlp asks for |
| "Requested format is not available" (#142), 360p by default (#156) | Sorts formats by preference and never filters on resolution or frame rate |
| Hangs at "Loading: 0.0%" without a cookie file (#153) | Cookies are optional everywhere |
| gallery-dl cannot read cookies on iOS | Exports them through yt-dlp to a temporary `cookies.txt` |
| A long failed link makes the resume dialog unusable (#93, #95, #100) | Shortens every link in a prompt and always offers **Discard** |
| `&` and quotes in links break the command | base64 between both halves |
| An old script stays behind after a shortcut update | The engine build is compared on every run |
