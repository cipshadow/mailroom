# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.2] — 2026-12-17

Security release. **v1.0.1 is superseded; please upgrade.** The v1.0.1 desktop
builds bundle oauthlib 4.0.0 and soupsieve 2.9.1, which have the advisories
listed below.

### Security
- Updated bundled dependencies: oauthlib 4.0.0 → 4.0.1 (rejects a device-code
  token request that does not present a real device code, CVE-2026-49272) and
  soupsieve 2.9.1 → 4.1.3 (fixes selector-parser denial-of-service bugs,
  including CVE-2026-126190 and CVE-2026-126191).
- **Python 3.11.5 or newer is required** (was 3.11). Every soupsieve release
  that includes those fixes requires 3.11.5.

## [1.0.1] — 2026-10-28

Security release. **v1.0.0 is superseded; please upgrade.** The v1.0.0 desktop
builds bundle an image library and a CA certificate list with known security
advisories, and Mailroom decodes images downloaded from newsletters and web
articles.

### Security
- Updated bundled dependencies: Pillow 12.3.0 → 13.0.0 (fixes memory-safety
  bugs in image decoding), certifi → 2026.10.23 (removes CA roots whose keys
  were compromised), urllib3 → 2.8.0, werkzeug → 3.1.9, oauthlib → 4.0.0.
- Downloaded images are now capped at 15 MB (checked up front and while
  streaming), may only be JPEG, PNG, GIF or WEBP, and are refused above
  50 million pixels before any pixel data is decoded.
- Release builds now install the exact versions pinned in `uv.lock` (verified
  by hash), so published binaries contain the dependency set that was tested.

### Changed
- **Python 3.11 or newer is required** (was 3.10). Pillow 13 dropped 3.10, and
  3.10 reaches end of life this month. Desktop-app users are unaffected.
- Golden-file tests now fail when a golden file is missing instead of writing it.
- GitHub Actions are pinned by commit SHA and Dependabot is enabled.

## [1.0.0] — 2026-08-29

First stable release. No functional changes from 0.4.5 - this marks the
desktop app, review-before-sending, and dedup fixes from the 0.4.x line as
production-ready.

## [0.4.5] — 2026-08-29

### Changed
- Dashboard's send button is now **Review & send**, not **Send now** —
  the old label promised an immediate action even though it opens the
  review screen (0.4.4) first.

## [0.4.4] — 2026-08-29

### Added
- **Review before sending.** "Send now" no longer fires immediately - it
  first shows every email currently labelled and not yet sent (subject,
  sender, date received - date only, no time), each with a checkbox,
  everything checked by default. Uncheck anything you don't want sent this
  time; leaving it all checked behaves exactly like the old immediate-send
  button. Digest/single mode and the dry-run toggle moved to this screen.
  The scheduler and CLI are unaffected - only the dashboard's manual send
  goes through review.

## [0.4.3] — 2026-08-29

### Changed
- **Google sign-in success page now says what to do next.** Since OAuth
  opens in the system browser (0.4.1), finishing it lands you on a
  confirmation page in a new browser tab, separate from the desktop app's
  own window - previously silent about this, which read as a dead end. It
  now says plainly: you're connected, close this tab, switch back to the
  app.

## [0.4.2] — 2026-08-29

### Changed
- **Clearer "Gmail API not enabled" error.** Forgetting to click Enable on
  the Gmail API page is the single most common first-run mistake (caught
  live during a fresh-install test) - the setup wizard used to surface
  Google's raw, nested error JSON for this case. It now shows a short,
  actionable message with a direct link built from the project number
  Google's own error names, telling you exactly what to click and how to
  confirm it worked (the button changing from "Enable" to "Manage").
- `docs/google-cloud-setup.md`: the Enable-the-API step now spells out what
  success looks like and what the failure error means, instead of a single
  line easy to skim past - this exact mistake happened even with the
  previous wording.

## [0.4.1] — 2026-08-29

### Fixed
- **Desktop app: "Connect Google account" couldn't sign in.** v0.4.0's new
  native window (see 0.4.0 below) navigated the OAuth flow inside itself
  instead of the system browser - Google blocks passkeys and other secure
  sign-in methods inside embedded app windows, surfacing as a generic
  "Something went wrong" error with no way through. The two Google-account
  links now open in your regular browser (`target="_blank"`, which
  pywebview already routes to the system browser by default), where
  sign-in works normally.
- `docs/google-cloud-setup.md`: clarified the Organization field on project
  creation (leave it as "No organization" for a personal account), and
  recommended naming both the app and the OAuth client "Kindle Mailroom"
  for consistency across the console.

## [0.4.0] — 2026-08-28

### Fixed
- **Digest mode could resend an already-delivered newsletter.** `digest_already_sent()`
  only recognized a message as already sent if it had previously gone out
  *as a digest* - a message sent one-by-one first (no `digest_id`) was
  invisible to that check, so switching to digest mode later could
  re-deliver it. It now checks delivery status the same way one-by-one mode
  does, regardless of how the message was sent before.
- **Desktop app: Dock icon bounced indefinitely and never opened.** The
  packaged app opened the system browser instead of a window of its own, so
  macOS never saw it finish launching. It now opens a real native window
  (via `pywebview`) instead of the browser - normal Dock/Cmd+Tab behavior,
  no more stuck bounce.

### Added
- Delivery history and the dashboard now show each newsletter's own date
  alongside when it was sent to Kindle, and group rows from the same send
  run under one timestamp (the run's start time) instead of repeating it on
  every row.

## [0.3.4] — 2026-08-10

### Changed
- **Dropped the Intel macOS desktop build.** Three straight releases
  (`v0.3.0`-`v0.3.3`) failed the same way: the app crashed on launch with
  `Symbol not found: _SSL_get0_group_name`. Every attempted fix targeted
  the runner's system OpenSSL, which turned out to be the wrong target
  entirely - `cryptography` 50.0.0 publishes no macOS x86_64 wheel on
  PyPI (verified against the PyPI JSON API: only `macosx_11_0_arm64`).
  With no prebuilt wheel, pip builds it from source on Intel, and that
  build never links correctly once PyInstaller freezes it, regardless of
  which system OpenSSL is present - arm64 was never affected because its
  official wheel statically links its own OpenSSL and never touches the
  system copy. This is an upstream wheel-availability gap, not something
  fixable in this project's build config. Apple Silicon and Windows
  desktop apps are unaffected; Intel Mac users can still run Kindle
  Mailroom via `pipx install` (see README Quickstart).

## [0.3.3] — 2026-08-10

Tag exists; the `brew update` fix was verified via a dispatch run (not a
tag) and genuinely did upgrade OpenSSL to 3.6.3, but mac-intel still
crashed with the identical error - proof the OpenSSL-version theory was
wrong all along (see 0.3.4 for the actual root cause). No tag was pushed
for this dispatch run, but the version number is retired here for
continuity with the CHANGELOG history above.

## [0.3.2] — 2026-08-10

Tag exists; release run failed on mac-intel again (see 0.3.3). No assets
were published under this version.

## [0.3.1] — 2026-08-10

Tag exists; release run failed (see 0.3.2). No assets were published under
this version.

## [0.3.0] — 2026-07-30

Free, unsigned desktop apps for macOS and Windows — no Python, no terminal.

### Added
- **Desktop apps** for macOS (Apple Silicon and Intel) and Windows, downloadable
  from [Releases](https://github.com/cipshadow/mailroom/releases/latest).
  Double-click to launch; the browser opens straight to the setup wizard, same
  as the command-line version. See
  [docs/install-desktop.md](docs/install-desktop.md) for first-launch steps
  (they're unsigned, so the OS warns you once) and where data/logs live.
- **A Quit control** in the footer of every page — the desktop apps have no
  terminal to `Ctrl+C`, so this is now the one way to stop the server on any
  platform. Confirms first if a send is in progress.
- Opening the app while it's already running now finds the running instance
  and opens it, instead of failing to bind the port or starting a second copy.

### Changed
- **New default labels for fresh installs**: `Mailroom/Send next 📤` (watched)
  and `Mailroom/Sent ✅` (delivered), both nested under one `Mailroom` heading
  in Gmail's sidebar. Existing installs keep whatever labels they configured.
- **Every labelled email is now sent, read or unread.** Previously only unread
  mail was picked up, which silently skipped anything you'd already opened.
  The old behavior is available as an "Only send unread emails" toggle in
  Settings. `send --include-read` still forces read mail for one run.
- **No send limit by default.** "Max emails per run" now defaults to 0
  (no limit — pages through everything labelled); set a number in Settings to
  cap it. Existing installs keep their saved limit.
- No behavior change for existing pipx/pip installs from the desktop-app work
  itself — the desktop app is an additional way to run the same code, not a
  replacement.

### Added
- **A "Build without sending (dry run)" checkbox on the dashboard.** The
  underlying dry-run support already existed (and was already reachable from
  the CLI), but nothing in the web UI could set it — there was no way to
  preview a send from the app itself without actually emailing your Kindle.
  It writes the EPUB to `<data folder>/epubs` without sending it; the
  Settings page now documents that path and points to Kindle Previewer
  (Amazon's free desktop app) for checking layout across device sizes
  before anything goes out for real.

### Changed
- **Digest articles now force a page break before each one**, and end with
  a small "∿∿∿" mark rather than running straight into the next article's
  text. Each article's byline also now says "Article 2 of 5" so its
  position in the digest is clear without checking the table of contents.
  The break is declared both ways (`page-break-before` and the modern
  `break-before: page`) since Send-to-Kindle's server-side KFX conversion
  has a history of not reliably honoring the older property alone — this
  couldn't be verified against a real device or Kindle Previewer from here,
  so if it's still not breaking for you, say so.

### Fixed
- **Digest mode grouped every newsletter on a shared sending platform into
  one combined weekly digest**, regardless of who wrote it — every Substack
  author sends from a `*.substack.com`-family address, so they all collapsed
  into one "Substack" document. Digests are now grouped by the sender's
  display name instead of their email domain.
- Digest titles were `[sender] [ISO date]`, paired with a filename that
  repeated the date again (`2026-07-30 - Substack 2026-07-30.epub`) — visibly
  duplicated. Digest titles (and the email subject) are now
  `[blog name] - dd/m digest`, e.g. `Lenny's Newsletter - 30/7 digest`.
- Google sign-in could fail with `invalid_grant: Missing code verifier` on
  every connection attempt. The OAuth callback rebuilt the PKCE flow from
  scratch instead of reusing the code verifier generated at the start of
  sign-in; it's now carried through the session like the OAuth state already
  was.
- If sign-in succeeded but reading your Gmail address failed (e.g. the Gmail
  API wasn't enabled yet), the wizard marked "Connect account" as done and
  stranded you on step 3 with no way to retry the connection. It now returns
  to step 2 so you can reconnect.

## [0.2.0] — 2026-07-28

Onboarding overhaul plus a batch of device-verified rendering fixes.

### Added
- **Guided Google Cloud setup.** Each step in the wizard now deep-links straight
  to the right console page (create project → enable Gmail API → consent screen
  → create client) instead of describing a path to navigate by hand, with a
  fallback note for when Google rearranges the console.
- **Progress indicator** in the setup wizard ("Step 2 of 3"), so it's clear how
  much is left. Step 3 can now show a completed state and a link onward.
- **"How do I label an email?" explainer** in the wizard and in Settings —
  covering Gmail on the web, Gmail on a phone, and creating a filter to label a
  newsletter automatically. It also spells out that only *unread* labelled
  emails are picked up.
- **"Start over" button** in the wizard. Previously, an OAuth client that was
  well-formed but wrong left you stuck: Settings (with its *Forget credentials*
  button) sits behind the setup gate, so the only way out was deleting files by
  hand.
- Screenshots in the README, a favicon, and this changelog.

### Changed
- **Default labels are now `Send to Kindle` and `Send to Kindle/Sent`** (was
  `Reading` / `Kindle/Sent`). The `/` makes the sent label nest under the
  watched label in Gmail's sidebar, so you can browse everything already
  delivered. **Existing installs keep their saved labels** — a saved config
  always wins over these defaults, so this only affects fresh setups.
- `@free.kindle.com` addresses are accepted everywhere. They were documented as
  supported but rejected by the address check, which hard-blocked anyone
  following the docs.
- Renaming a label in Settings now creates it in Gmail. Previously the rename
  saved fine and then every send failed with `LabelNotFoundError`.
- Failing to pre-create labels during setup now shows a warning instead of only
  writing to the log — setup still completes.
- A rejected Kindle address no longer discards the label and digest choices you
  just typed.
- Running the app on a port that's already in use prints what to do next
  instead of a traceback.
- The history page and its confirmation dialog use your configured label name
  rather than a hardcoded "reading label".

### Fixed
- Newsletters whose templates wrap the body in `<center>` are no longer
  centre-aligned on the device. The `<center>` element survived sanitization
  because, unlike `align=`/`style=`, it has no attribute to strip.
- Inline icons no longer render enormous. Senders often declare image size only
  in CSS (`style="width: 14px"`); that was invisible to the size logic, which
  fell back to the source file's dimensions — so a 14px icon shipped at its full
  512px size. Pixel sizes are now lifted out of `style=` before it is stripped,
  which also means such icons are correctly filtered out as decorative chrome.

## [0.1.0]

Initial release: Gmail label → EPUB → Kindle, weekly digests, URL-to-Kindle,
delivery history, in-app scheduling, and a local setup wizard.
