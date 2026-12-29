# Troubleshooting

Try these first. They fix most problems.

1. **Tools, Update yt-dlp and gallery-dl.**
2. Open the link in your browser to check that it still works.
3. **Tools, Health check.** Anything marked ✕ is the cause.

## Messages from iDLP

| Message | What to do |
|---|---|
| The site wants you to sign in | [Sign in](guide.md#private-and-age-restricted-posts). Turning off your VPN can also help. |
| The site refused the download | Wait a few minutes and try again. If it continues, set **yt-dlp channel** to **Nightly** in **Settings, Updates**. |
| The site is limiting you | You downloaded a lot in a short time. Wait an hour. |
| This website is not supported | For photos, use **Gallery**. Otherwise share the page of the video itself, not a feed or a search page. |
| No matching quality | Set **Quality** to **Best available**. |
| No usable version of … | Update a-Shell in the App Store. yt-dlp needs a newer Python than your version has. |
| iDLP stopped unexpectedly | Run it again. iOS sometimes closes a-Shell when memory runs low. If it happens every time, use **Tools, Clean up**. |

## iPhone and iPad

**The download finished but I am still in a-Shell.** Run iDLP again. It picks up the finished file.

**"Could not find a shortcut" at the end.** The shortcut has to be called exactly `iDLP`. If you added it twice, delete the copy named `iDLP 1`.

**"There was a problem running the shortcut."** Open a-Shell once, then try again. If that does not help, restart the device. Shortcuts occasionally loses its connection to other apps.

**`can't open file 'idlp.py'` in a-Shell.** The engine could not be unpacked. Update a-Shell in the App Store, then run iDLP again.

**A file is missing when saving.** Check that **Settings, Apps, Shortcuts** on your device allows access to a-Shell mini, then run iDLP again.

**Photos does not accept the video.** Set **Compatibility** to **Plays everywhere** and **File type** to **MP4** in **Settings, Video**.

**The terminal stays black.** That happens when a-Shell was closed halfway through a download. The next finished download resets it. To reset it now, run `config -d` in a-Shell. To keep it off, turn off **Black terminal** in **Settings, Advanced**.

## Mac

**"This shortcut cannot be run because this action is a scripting action..."** In Shortcuts, open **Settings, Advanced** and turn on **Allow Running Scripts**.

**Cookies from Safari do not work.** Give Terminal Full Disk Access in **System Settings, Privacy & Security**.

**I do not want a Terminal window.** Turn off **Progress window** in **Settings, Mac**.

## Start over

**Tools, Clean up** removes the download tools and unfinished files but keeps your settings. **Tools, Reset settings** does the opposite. **Tools, Uninstall** removes everything, and the next run installs iDLP again.

## Report a bug

Include the text behind **Show details** and the result of the health check. If the same link also fails in plain yt-dlp, report it [there](https://github.com/yt-dlp/yt-dlp/issues) instead.
