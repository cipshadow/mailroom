# 📬 Kindle Mailroom

[![CI](https://github.com/cipshadow/mailroom/actions/workflows/ci.yml/badge.svg)](https://github.com/cipshadow/mailroom/actions/workflows/ci.yml)

Kindle Mailroom sends your Gmail newsletters — and any web article — to your
Kindle as clean, readable EPUBs. Label an email in Gmail, and it shows up on
your Kindle. It runs entirely on your own machine: no server, no account, no
middleman.

**Requirements:** a Mac with Apple silicon or a Windows PC for the desktop
app (nothing else to install), or Python 3.11.5 or newer to run it from the
command line. The command-line version also runs on Linux.

![The Kindle Mailroom dashboard](docs/images/dashboard.png)

## Installing

Download the desktop app, or install it from the command line if you already
use Python. Linux users should use the command line — there is no Linux
desktop build.

The Mac and Windows apps are not signed. It's a free open-source app built
by an indie developer, without a paid signing certificate, and the source is
right here. Your computer will ask you to confirm the first time you open
it. That's expected, and you only have to do it once per download.

### macOS

1. Download the latest release from the
   [GitHub Releases page](https://github.com/cipshadow/mailroom/releases).
   Choose the Mac file — the zip whose name ends in `mac-arm64.zip`.
2. Double-click the zip to open it, then move **Kindle Mailroom** into your
   **Applications** folder.
3. Open the app. macOS says it can't verify the developer:
   - **macOS 15 Sequoia and later:** go to **System Settings**, then
     **Privacy & Security**, scroll down, and click **Open Anyway**.
     Confirm when macOS asks.
   - **Older macOS:** right-click the app and choose **Open**.

Prefer Terminal? Run this once, then open the app normally:

```bash
xattr -dr com.apple.quarantine "/Applications/Kindle Mailroom.app"
```

The app opens the setup wizard.

### Windows

1. Download the latest release from the
   [GitHub Releases page](https://github.com/cipshadow/mailroom/releases).
   Choose the Windows file (the `.exe`).
2. Open it. SmartScreen says Windows protected your PC. Click **More info**,
   then **Run anyway**.

The app opens the setup wizard.

See [docs/install-desktop.md](docs/install-desktop.md) for where your data
and logs live, how to quit, and why there's no auto-update.

### Or: the command line (all platforms, including Linux)

Requires **Python 3.11.5 or newer**.

```bash
pipx install git+https://github.com/cipshadow/mailroom@v1.0.0
kindle-mailroom
```

<details>
<summary>No pipx? Use pip, or install from a clone</summary>

```bash
pip install git+https://github.com/cipshadow/mailroom@v1.0.0
# …or, to hack on it:
git clone https://github.com/cipshadow/mailroom
cd mailroom && pip install -e ".[dev]"
```
</details>

Either way, `kindle-mailroom` with no arguments starts the local web app and
opens your browser to the setup wizard.

These commands install the current published release tag rather than the
mutable default branch. Download a newer release or change the tag explicitly
when you choose to upgrade.

![The setup wizard](docs/images/setup-wizard.png)

It walks you through two one-time things:

1. **A Google key of your own** (~5 minutes; every step is a direct link into
   the Google Cloud console — see [docs/google-cloud-setup.md](docs/google-cloud-setup.md)).
   There's no server behind this app, so there's no shared key it could use;
   your own OAuth client means only you can authorise access to your mail.
2. **Your Kindle's email address**, plus adding your Gmail address to Amazon's
   approved sender list (see [docs/amazon-kindle-setup.md](docs/amazon-kindle-setup.md)) —
   without that, Amazon silently drops everything.

## Features

- **Gmail → Kindle**: label any email (default label: `Mailroom/Send next 📤`) and
  Kindle Mailroom converts it to a clean EPUB — strips ads, tracking pixels,
  and layout cruft, sizes images the way the sender intended — and emails it
  to your Kindle.
- **Digest modes**: bundle emails into weekly digests per sender or choose
  **One digest for this batch** under **Review & send** to combine every
  checked email across all senders into one EPUB with a table of contents.
- **URL → Kindle**: paste any article link and get the same clean-EPUB
  treatment, no email required.
- **Delivery history**: see what's been sent, restore items for resending.
- **Scheduling**: automatic daily/weekly sends, or hook into your OS
  scheduler for fully unattended delivery.
- **Local web UI**: a setup wizard and dashboard in your browser — no config
  files to hand-edit.

## Daily use

Label an email `Mailroom/Send next 📤` in Gmail, press **Review & send**, check
what's about to go out, and it lands on your Kindle within a few minutes. The
wizard shows you how to apply a label on web and mobile, and how to have Gmail
label a newsletter automatically.

![Labelling help in the wizard](docs/images/label-howto.png)

- Every labelled email is sent, read or unread — the label is the signal.
  (Prefer skipping already-opened mail? Turn on unread-only in **Settings**.)
- Delivered emails move to `Mailroom/Sent ✅`, right next to the watched label
  under the `Mailroom` heading in Gmail's sidebar — so `Send next` always shows
  exactly what's still queued, and `Sent` is your delivery archive.
- **Web articles**: go to **Send a URL**, paste one or more links (one per line).
- **Automatically**: turn on a schedule in **Settings**, or see
  [docs/scheduling.md](docs/scheduling.md) for cron/launchd/Task Scheduler.

## Command line

The web app is the friendly path, but everything works headlessly too — this is
what you point cron or launchd at.

| Command | What it does |
|---|---|
| `kindle-mailroom` | Start the web app (same as `web`) |
| `kindle-mailroom web [--port N] [--no-browser]` | Start the web app explicitly |
| `kindle-mailroom send` | Send labelled emails now, using your saved settings |
| `kindle-mailroom send --digest` / `--no-digest` | Override digest mode for one run |
| `kindle-mailroom send --batch-digest` | Combine this run's emails across all senders into one EPUB |
| `kindle-mailroom send --limit N --dry-run` | Cap how many (0 = all), or build without sending |
| `kindle-mailroom send --resend --include-read` | Re-send delivered mail / include read mail |
| `kindle-mailroom send-url URL... [-n] [-c]` | Send article URLs (number them, sort by date) |
| `kindle-mailroom list` | Show delivery history |
| `kindle-mailroom restore` | Move sent emails back to the watched label |
| `kindle-mailroom mark-read MESSAGE_ID` | Mark one delivery as read |
| `kindle-mailroom --version` | Print the version |

## FAQ / Troubleshooting

**My OS says the desktop app is from an "unknown publisher."** Expected.
See [Installing](#installing) for the one-time steps to open it anyway.

**How do I quit the desktop app?** There's a **Quit** link in the footer of
every page — it has no terminal to `Ctrl+C`.

**Google shows an "unverified app" warning.** Expected — it's your own app,
just not submitted for Google's public review. Click Continue.

**A document never arrived.** Check that your Gmail address is on Amazon's
*Approved Personal Document E-mail List* (see the Amazon setup doc), and
check your Kindle address is correct on the Settings page.

**"invalid_grant" or "reconnect required."** Google expires OAuth tokens for
apps in testing mode after 7 days of inactivity. Go to **Settings → Reconnect
Google account** — takes a few seconds.

**I'm stuck in the setup wizard.** Use **Start over** at the bottom of the
wizard: it deletes the stored Google key and sign-in so you can upload a
different one, keeping your Kindle address and label settings.

**Amazon rejected the file with an E999 error.** This shouldn't happen —
Kindle Mailroom specifically sanitizes HTML to avoid the empty-tag issue
that causes it. If you hit one anyway, please open an issue with the
newsletter's sender.

**An email was skipped.** Emails under ~200 words are treated as too thin to be
worth a Kindle document. They're moved to your sent label (and out of the
inbox) without being delivered, so they don't get picked up again.

**Where is my data stored?** Not in this repo — everything lives in your OS
user-data directory, whose path is shown on the Settings page. See
[SECURITY.md](SECURITY.md).

## Contributing

Issues and PRs welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). Changes are
listed in [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE)
