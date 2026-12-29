<p align="center">
  <img src="assets/banner.png" alt="iDLP. Share a link. Keep the video. yt-dlp and gallery-dl for iPhone, iPad and Mac." width="100%">
</p>

<p align="center">
  <a href="https://github.com/Shiawaseu/iDLP/releases/latest"><img src="https://img.shields.io/github/v/release/Shiawaseu/iDLP?style=flat-square&label=release&labelColor=000&color=333" alt="Latest release"></a>
  <a href="https://github.com/Shiawaseu/iDLP/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/Shiawaseu/iDLP/ci.yml?branch=main&style=flat-square&label=tests&labelColor=000" alt="Test status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-333?style=flat-square&labelColor=000" alt="MIT license"></a>
</p>

<p align="center">
  <b><a href="https://github.com/Shiawaseu/iDLP/releases/latest">Download</a></b> ·
  <a href="#install">Install</a> ·
  <a href="docs/guide.md">Guide</a> ·
  <a href="docs/troubleshooting.md">Troubleshooting</a> ·
  <a href="#build-it-yourself">Build it yourself</a>
</p>

iDLP is one Apple shortcut that saves video, audio and photo galleries from the web. Share a link, pick what you want, and it lands in Photos or Files. The downloading is done on your own device by [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [gallery-dl](https://github.com/mikf/gallery-dl), which iDLP installs and keeps up to date for you.

<p align="center">
  <img src="assets/terminal.svg" alt="iDLP downloading a video: finished steps, a white progress bar on black, speed and time left" width="560">
</p>

## Install

### iPhone and iPad

1. Install **[a-Shell mini](https://apps.apple.com/us/app/a-shell-mini/id1543537943)** from the App Store. It is free. If you already have the full a-Shell, that works too.
2. On your device, open the **[latest release](https://github.com/Shiawaseu/iDLP/releases/latest)** and download **`iDLP.shortcut`**.
3. Open the downloaded file and tap **Add Shortcut**. Keep the name `iDLP`.
4. Open a video in any app, tap **Share**, then **iDLP**, then **Video**.
5. When Shortcuts asks for permission, choose **Always Allow**.

The first run takes about a minute, because iDLP sets up its download tools. Keep a-Shell open until you are back in Shortcuts.

### Mac

1. Download **`iDLP.shortcut`** from the **[latest release](https://github.com/Shiawaseu/iDLP/releases/latest)**.
2. Open it and click **Add Shortcut**. Keep the name `iDLP`.
3. In the Shortcuts app, open **Settings**, then **Advanced**, and turn on **Allow Running Scripts**.
4. Copy a link and run **iDLP**. Downloads go to `Downloads/iDLP`.

You do not need a-Shell, Homebrew, Python or ffmpeg on a Mac. iDLP uses your copies if you have them and otherwise fetches its own.

### Update or remove

- **Download tools** update themselves. **Tools, Update yt-dlp and gallery-dl** does it right away.
- **iDLP itself:** the main menu tells you about a new version. Delete the old shortcut, then add the new one. Your settings stay.
- **Remove:** run iDLP, choose **Tools**, then **Uninstall**, and delete the shortcut.

Something not working? See [Troubleshooting](docs/troubleshooting.md).

## What it does

| Menu | What you get |
|---|---|
| **Video**, **Audio** | A download with your default settings, right away |
| **Playlist** | Every item, or a range such as `1-10` |
| **Gallery** | Photos, posts and whole albums |
| **Choose options** | Another quality or format, subtitles, a clip between two times, or only the cover image |
| **Settings** | [35 settings](docs/settings.md): quality, SponsorBlock, subtitles, file names, proxy, extra yt-dlp options and more |
| **Tools** | Update, sign in to a website, health check, clean up, uninstall |

- **Repairs itself.** If a download fails in a way an update could fix, iDLP updates yt-dlp and tries again. If a new release does not start, it goes back to the previous one.
- **Picks up where it stopped.** Interrupted downloads continue, and a file that could not be saved is offered again.
- **Skips the menu if you like.** Set **Settings, General, When I share a link** to video, audio or gallery.

On iPhone, keep a-Shell in front during a download, because iOS pauses apps in the background.

## Build it yourself

You need a **Mac** with **Python 3.11 or newer**, because only macOS can sign shortcuts. There is nothing else to install. Check your version with `python3 --version`; if it is older, get a new one from [python.org](https://www.python.org/downloads/macos/).

**1. Get the code**

```sh
git clone https://github.com/Shiawaseu/iDLP.git
cd iDLP
```

**2. Build and sign the shortcut**

```sh
python3 scripts/build.py --sign
```

The last line should read `dist/iDLP.shortcut: … KB, signed`. Signing sends the shortcut to Apple, so you have to be online.

**3. Add it to Shortcuts**

```sh
open dist/iDLP.shortcut
```

Click **Add Shortcut**. For your iPhone or iPad, AirDrop `dist/iDLP.shortcut` to it and open it there.

**Changed something?** Run the tests before you build:

```sh
python3 -m unittest discover -s tests
```

**No Mac?** Fork this repository, turn on Actions in the fork, and push a tag that matches the `VERSION` file, such as `v1.0.0`. GitHub then builds the shortcut on a Mac and publishes it as a release. If Apple refuses to sign it there, the release stays a draft and still needs a Mac.

[How it works](docs/development.md) explains the code, how to add a setting and how to publish a release.

## Where iDLP comes from

iDLP would not exist without **[SW-DLT](https://github.com/net00-1/SW-DLT)** by [net00](https://github.com/net00-1). Since 2020 it showed that a shortcut could drive yt-dlp and gallery-dl through a-Shell, with no jailbreak, no server and no computer. A lot of people relied on it.

It was also at the mercy of everything around it. iOS updates, a-Shell updates and changes at YouTube each broke it in new ways, and the project is now archived.

iDLP is a new project built on that idea. It shares no code with SW-DLT, but its [issue tracker](https://github.com/net00-1/SW-DLT/issues) was the to-do list:

| What kept breaking | What iDLP does |
|---|---|
| Shortcuts failed at the very last step on newer iOS versions | Reads finished files with Apple's own file action |
| "No module named yt_dlp" after an update went wrong | Switches to a new version only once it is completely installed, and can go back |
| The YouTube app opened in the middle of a download | Fixes the script that caused it, before it runs |
| Missing formats and error 403 | Installs exactly the helper version that yt-dlp asks for |
| Settings were on the SW-DLT roadmap | 35 of them, saved, in native menus |

The [full list with issue numbers](docs/development.md#problems-this-design-avoids) is in the development notes. Thank you, net00, and everyone who reported those bugs.

## Privacy

iDLP has no server and collects nothing. Downloads go straight from the website to your device. Apart from the sites you download from, it contacts:

- PyPI, for the download tools
- GitHub, to check for a new version of iDLP
- SponsorBlock, only if you turn it on
- GitHub, on a Mac without Python, to fetch Python through [uv](https://github.com/astral-sh/uv)

## License and credits

iDLP is free and open source under the [MIT License](LICENSE). Use it, change it, share it, sell it; just keep the license notice.

The hard work is done by [yt-dlp](https://github.com/yt-dlp/yt-dlp), [gallery-dl](https://github.com/mikf/gallery-dl), [a-Shell](https://github.com/holzschu/a-shell) and [yt-dlp-apple-webkit-jsi](https://github.com/grqz/yt-dlp-apple-webkit-jsi). They are not part of this repository, are downloaded separately, and keep their own licenses.

Only download what you have the right to download. iDLP does not remove copy protection. It is not affiliated with these projects, with SW-DLT or with Apple.
