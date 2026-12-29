# Security

## Report a problem

Please report security problems privately, not in a public issue:

**[Report a vulnerability](https://github.com/Shiawaseu/iDLP/security/advisories/new)**

If that page is not available, open an issue that only asks for a private way to get in touch, without any details.

Useful to include: the iDLP version, your device and system version, what happens, and how to reproduce it. This is a hobby project, so there is no guaranteed response time and no bounty.

**Never post cookies.** A `cookies.txt` file works like a password: whoever has it can use your account. Remove cookies, and links that are private to you, from logs and screenshots before you share them. If you posted some by accident, sign out of that website on all devices.

## Supported versions

Only the [latest release](https://github.com/Shiawaseu/iDLP/releases/latest) gets fixes. Download iDLP only from this repository.

## What to know

- **Sign-in cookies** are used only on your device and sent only to the websites they belong to, by yt-dlp and gallery-dl. You can turn them off under **Settings, Accounts, Sign-in cookies**.
- **Download tools** come from [PyPI](https://pypi.org) and are updated automatically. iDLP checks every file against the checksum PyPI publishes. That catches damaged downloads, but not a release that was malicious from the start. You can change how often iDLP updates in **Settings, Updates**.
- **On a Mac**, the shortcut needs **Allow Running Scripts**. That setting applies to all your shortcuts, so only add shortcuts you trust.

## Somewhere else

Problems in the tools themselves belong with their projects: [yt-dlp](https://github.com/yt-dlp/yt-dlp/security), [gallery-dl](https://github.com/mikf/gallery-dl), [a-Shell](https://github.com/holzschu/a-shell).
