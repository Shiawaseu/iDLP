# Using iDLP

## Start a download

Share a link to **iDLP** from any app, or copy a link and run the shortcut. Text that contains links works too. If it contains several, iDLP downloads all of them.

**Video** and **Audio** start right away with your [settings](settings.md). **Choose options** asks first and leaves your settings alone.

A link that points to one video inside a playlist downloads only that video. Use **Playlist** for all of them.

## When it finishes

On iPhone and iPad you return to Shortcuts and choose between Photos, Files, the share sheet and a preview. To always do the same thing, set **Settings, General, After downloading**.

Photos accepts MP4, MOV and images. With **Save to Photos**, anything else, such as MKV or audio, goes to the share sheet instead.

More than 20 files arrive as one zip. **Settings, General, Multiple files** changes that.

On a Mac, files go to `Downloads/iDLP` and are shown in Finder. Both are in **Settings, Mac**.

## Quality

The default is 1080p in a format every Apple device can play and Photos can store. If a video does not exist in the quality you ask for, you get the closest one below it.

YouTube offers 4K only in VP9 and AV1. To get it, set **Quality** to 4K or Best and **Compatibility** to **Best quality**. Photos may refuse those files, so save them to Files and play them with an app such as VLC.

## Interrupted downloads

iOS pauses a-Shell when you switch apps or lock the screen. Return to a-Shell and the download goes on.

If it was stopped completely, run iDLP without sharing anything. It offers to continue from where it stopped. Sharing the same link again with the same settings also continues.

If a download finished but you never got back to Shortcuts, run iDLP again. It offers the finished file. The same happens if saving failed or you cancelled it: choose **Save it now** or **Discard**.

## Private and age-restricted posts

**iPhone and iPad:** choose **Tools, Sign in to a website**, enter its address, and sign in on the page that opens. This uses a-Shell's own browser, so being signed in in Safari is not enough. Later downloads use that sign-in automatically.

**Mac:** choose your browser in **Settings, Accounts, Mac browser**. Safari also requires Full Disk Access for the app that runs the download, which is Terminal, or Shortcuts when the progress window is off.

**Any device:** you can put a `cookies.txt` in the iDLP folder. It is then used instead of browser cookies.

Websites can restrict accounts that download a lot. Consider a second account, or set **Sign-in cookies** to **Never**.

## Extra options

**Settings, Advanced** passes any [yt-dlp](https://github.com/yt-dlp/yt-dlp#usage-and-options) or [gallery-dl](https://github.com/mikf/gallery-dl/blob/master/docs/options.md) option along. For example, `--write-description` saves the description next to the video.

## Where things are

| | iPhone and iPad | Mac |
|---|---|---|
| iDLP folder | Files, On My iPhone, a-Shell mini, iDLP | `~/Library/Application Support/iDLP` |
| Last log | `idlp.log` in that folder | `idlp.log` in that folder |

Finished files stay in the folder on your phone until the next download, in case you cancel the share sheet. **Tools, Clean up** frees the space now.

## Remove iDLP

Choose **Tools, Uninstall**, then delete the shortcut.
