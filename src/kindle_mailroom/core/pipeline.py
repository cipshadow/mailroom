"""Orchestration: the send flows shared by the CLI, web UI, and scheduler.

All progress goes through a callback so the CLI can print and the web job
runner can stream to the browser. Nothing here reads stdin.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Literal

from ..config import Config, epub_dir
from . import gmail_client as gc
from .epub_build import (
    make_safe_filename,
    message_to_epub,
    messages_to_batch_digest_epub,
    messages_to_digest_epub,
    url_to_epub,
)
from .epub_upload import StagedFile
from .models import GmailMessage, SendReport, digest_title, group_messages_by_sender_week
from .sanitize import count_words
from .store import Store, now_iso
from .urlfetch import download_images, fetch_article, get_article_date

ProgressFn = Callable[[str], None]
DigestMode = bool | Literal["batch"]

MIN_WORDS = 200  # emails thinner than this aren't worth a Kindle document


def send_labelled(
    service,
    store: Store,
    config: Config,
    *,
    digest: DigestMode | None = None,
    dry_run: bool = False,
    resend: bool = False,
    limit: int | None = None,
    unread_only: bool | None = None,
    message_ids: set[str] | None = None,
    skip_ids: set[str] | None = None,
    batch_id: str | None = None,
    progress: ProgressFn = print,
) -> SendReport:
    """Send emails carrying the source label to the Kindle address.

    limit/unread_only fall back to the config values when None; a limit of 0
    means "everything labelled". message_ids, when given, restricts the run
    to that subset of what's fetched - the dashboard's review screen sends
    the messages the user actually left checked, rather than everything
    fetch_labelled_messages found. A digest override of "batch" puts the
    selected emails into one EPUB regardless of sender, date or length."""
    # Emails the user unchecked on the review screen leave the queue for
    # good. Done before sending so a failed send still honours the choice;
    # a dry run changes nothing in Gmail.
    if skip_ids:
        if dry_run:
            progress(f"[dry-run] would skip {len(skip_ids)} unchecked email(s)")
        else:
            moved = gc.skip_messages(service, sorted(skip_ids),
                                     config.source_label, config.skipped_label)
            progress(f"Skipped {moved} unchecked email(s) -> \"{config.skipped_label}\"")
    if message_ids is not None and not message_ids:
        report = SendReport(dry_run=dry_run)
        progress(f"done: {report.summary()}")
        return report
    use_digest = config.digest if digest is None else digest
    effective_limit = config.send_limit if limit is None else limit
    effective_unread = config.unread_only if unread_only is None else unread_only
    messages = gc.fetch_labelled_messages(
        service, config.source_label, effective_limit, effective_unread,
        only_ids=message_ids,
    )
    if message_ids is not None:
        # fetch already skipped the unchecked ones; filter again so a fake
        # or older fetch that ignores only_ids still sends just the subset.
        messages = [m for m in messages if m.message_id in message_ids]
        progress(f"{len(messages)} selected for sending")
    else:
        progress(f"Found {len(messages)} message(s) in \"{config.source_label}\"")
    if use_digest == "batch":
        # Distinguish multiple batches sent or previewed on the same day.
        batch_id = batch_id or datetime.now(timezone.utc).isoformat(timespec="microseconds")
        return _send_batch_digest(service, store, config, messages, batch_id,
                                  dry_run=dry_run, resend=resend, progress=progress)
    batch_id = batch_id or now_iso()
    if use_digest:
        return _send_digest_mode(service, store, config, messages, batch_id,
                                 dry_run=dry_run, resend=resend, progress=progress)
    return _send_one_by_one(service, store, config, messages, batch_id,
                            dry_run=dry_run, resend=resend, progress=progress)


def _skip_thin(service, config: Config, message: GmailMessage,
               progress: ProgressFn, *, dry_run: bool) -> bool:
    word_count = count_words(message.html_body)
    if word_count >= MIN_WORDS:
        return False
    progress(f"skip (thin, {word_count} words): {message.subject}")
    # Relabelling is a mutation of the user's mailbox, so it has to respect
    # dry_run - otherwise `send --dry-run` silently strips the source label
    # and marks thin messages read, which is the opposite of a no-op.
    if not dry_run:
        gc.move_to_sent_label(service, message.message_id, config.source_label,
                              config.sent_label, config.mark_read)
    return True


def _send_one_by_one(service, store: Store, config: Config, messages: list[GmailMessage],
                     batch_id: str, *, dry_run: bool, resend: bool, progress: ProgressFn) -> SendReport:
    """Send one EPUB per email (original mode)."""
    report = SendReport(dry_run=dry_run)
    for message in messages:
        if store.already_sent(message.message_id) and not resend:
            report.skipped += 1
            continue

        if _skip_thin(service, config, message, progress, dry_run=dry_run):
            report.skipped += 1
            continue

        epub_path = message_to_epub(message, epub_dir(), resend=resend, progress=progress)
        if dry_run:
            progress(f"[dry-run] {message.subject} -> {epub_path}")
            continue

        send_title = f"[resend] {message.subject}" if resend else message.subject
        gc.send_epub_to_kindle(service, epub_path, send_title,
                               config.gmail_address, config.kindle_email)
        store.record_sent(message, epub_path, config.kindle_email, batch_id=batch_id)
        gc.move_to_sent_label(service, message.message_id, config.source_label,
                              config.sent_label, config.mark_read)
        report.sent += 1
        progress(f"sent: {message.subject}")
        time.sleep(config.send_delay)

    progress(f"done: {report.summary()}")
    return report


def _send_digest_mode(service, store: Store, config: Config, messages: list[GmailMessage],
                      batch_id: str, *, dry_run: bool, resend: bool, progress: ProgressFn) -> SendReport:
    """Send weekly digests grouped by sender."""
    report = SendReport(dry_run=dry_run)

    filtered = []
    for message in messages:
        if _skip_thin(service, config, message, progress, dry_run=dry_run):
            report.skipped += 1
            continue
        filtered.append(message)

    groups = group_messages_by_sender_week(filtered)

    for (sender_name, week_start), group_messages in sorted(groups.items()):
        digest_id = f"{sender_name}-{week_start}"
        title = digest_title(sender_name, week_start)

        already = store.digest_already_sent([m.message_id for m in group_messages])
        if already and not resend:
            progress(f"skip (digest already sent) {title}")
            report.skipped += len(group_messages)
            continue

        epub_path = messages_to_digest_epub(group_messages, sender_name, week_start,
                                            epub_dir(), progress=progress)
        if dry_run:
            progress(f"[dry-run] {title} -> {epub_path}")
            continue

        gc.send_epub_to_kindle(service, epub_path, title,
                               config.gmail_address, config.kindle_email,
                               attachment_filename=f"{make_safe_filename(title, 'Digest')}.epub")
        for msg in group_messages:
            # sender_domain is the store's historical column name; it now
            # holds the sender display name used to group the digest.
            store.record_sent(msg, epub_path, config.kindle_email,
                              digest_id=digest_id, sender_domain=sender_name, batch_id=batch_id)
            gc.move_to_sent_label(service, msg.message_id, config.source_label,
                                  config.sent_label, config.mark_read)

        report.sent += 1
        progress(f"sent digest {title} ({len(group_messages)} articles)")
        time.sleep(config.send_delay)

    progress(f"done: {report.summary()} (digests)")
    return report


def _message_datetime(message: GmailMessage) -> datetime:
    try:
        sent_at = datetime.fromisoformat(message.date)
    except ValueError:
        return datetime.max.replace(tzinfo=timezone.utc)
    return sent_at if sent_at.tzinfo else sent_at.replace(tzinfo=timezone.utc)


def _send_batch_digest(service, store: Store, config: Config, messages: list[GmailMessage],
                       batch_id: str, *, dry_run: bool, resend: bool, progress: ProgressFn) -> SendReport:
    report = SendReport(dry_run=dry_run)
    pending = [m for m in messages if resend or not store.already_sent(m.message_id)]
    report.skipped = len(messages) - len(pending)
    if pending:
        pending.sort(key=_message_datetime)
        title = f"Mailroom Digest - {batch_id[:16].replace('T', ' ')}"
        digest_id = f"batch-{batch_id}"
        epub_path = messages_to_batch_digest_epub(pending, title, digest_id, epub_dir(), progress=progress)
        if dry_run:
            progress(f"[dry-run] {title} ({len(pending)} emails) -> {epub_path}")
        else:
            gc.send_epub_to_kindle(service, epub_path, title,
                                   config.gmail_address, config.kindle_email,
                                   attachment_filename=f"{make_safe_filename(title, 'Mailroom Digest')}.epub")
            # Record the entire delivery before touching Gmail labels. A
            # label error must not cause part of the digest to be sent again.
            store.record_messages_sent(pending, epub_path, config.kindle_email,
                                       digest_id=digest_id, batch_id=batch_id)
            report.sent = 1
            progress(f"sent digest {title} ({len(pending)} emails)")
            for message in pending:
                try:
                    gc.move_to_sent_label(service, message.message_id, config.source_label,
                                          config.sent_label, config.mark_read)
                except Exception as exc:
                    report.errors.append(f"{message.subject}: {exc}")
                    progress(f"Could not update Gmail labels for {message.subject}: {exc}")

    progress(f"done: {report.summary()} (batch digest)")
    return report


def send_urls(
    service,
    store: Store,
    config: Config,
    urls: list[str],
    *,
    number: bool = False,
    chronological: bool = False,
    progress: ProgressFn = print,
) -> SendReport:
    """Fetch each URL, build an EPUB, and send it to the Kindle address."""
    report = SendReport()
    batch_id = now_iso()

    if chronological or (number and len(urls) > 1):
        progress(f"Sorting {len(urls)} article(s) chronologically...")
        dated = [(get_article_date(u), u) for u in urls]
        dated.sort(key=lambda x: x[0])
        urls = [u for _, u in dated]

    numbering = number and len(urls) > 1
    for i, url in enumerate(urls, 1):
        prefix = f"{i} " if numbering else ""
        try:
            progress(f"Fetching: {url}")
            title, html_body = fetch_article(url)
            display_title = f"{prefix}{title}"
            html_body, images = download_images(html_body, url)
            progress(f"  {display_title} — embedded {len(images)} image(s)")

            epub_path = url_to_epub(display_title, html_body, url, epub_dir(), image_items=images)
            progress(f"  EPUB: {epub_path.name} ({epub_path.stat().st_size // 1024}KB)")

            gmail_id = gc.send_epub_to_kindle(service, epub_path, display_title,
                                              config.gmail_address, config.kindle_email)
            store.record_url_sent(url, display_title, epub_path, config.kindle_email, gmail_id,
                                  batch_id=batch_id)
            report.sent += 1
            progress(f"  sent ({gmail_id})")
        except Exception as exc:
            report.errors.append(f"{url}: {exc}")
            progress(f"  ERROR: {exc}")

    progress(f"done: {report.summary()}")
    return report


def send_files(
    service,
    store: Store,
    config: Config,
    stage_dir: Path,
    files: list[StagedFile],
    *,
    batch_id: str | None = None,
    resend_duplicates: bool = False,
    progress: ProgressFn = print,
) -> SendReport:
    """Send staged EPUB uploads to the Kindle address, byte for byte.

    Files whose content hash was already sent are skipped unless
    resend_duplicates is set (the review screen lets the user opt in)."""
    report = SendReport()
    batch_id = batch_id or now_iso()
    for staged in files:
        path = stage_dir / staged.stored
        try:
            if store.already_sent(staged.message_id) and not resend_duplicates:
                progress(f"skip (already sent): {staged.name}")
                report.skipped += 1
                continue
            filename = f"{make_safe_filename(staged.title, 'Book')}.epub"
            gmail_id = gc.send_epub_to_kindle(service, path, staged.title,
                                              config.gmail_address, config.kindle_email,
                                              attachment_filename=filename)
            store.record_file_sent(staged.message_id, staged.title, staged.name, path,
                                   config.kindle_email, gmail_id, batch_id=batch_id)
            report.sent += 1
            progress(f"sent: {staged.title} ({staged.name})")
            time.sleep(config.send_delay)
        except Exception as exc:
            report.errors.append(f"{staged.name}: {exc}")
            progress(f"  ERROR {staged.name}: {exc}")
    progress(f"done: {report.summary()}")
    return report


def restore_sent(service, store: Store, config: Config, progress: ProgressFn = print) -> int:
    """Move sent messages back to the source label so they can be resent."""
    source_label_id = gc.ensure_label(service, config.source_label)
    sent_label_id = gc.get_label_id(service, config.sent_label)

    rows = store.sent_message_ids()
    restored = 0
    for message_id, subject in rows:
        if message_id.startswith(("url:", "file:")):
            continue
        try:
            gc.restore_message(service, message_id, source_label_id, sent_label_id)
            store.mark_pending(message_id)
            progress(f"restored: {subject}")
            restored += 1
        except Exception as exc:
            progress(f"skipped {subject}: {exc}")
    progress(f"done: {restored} restored to \"{config.source_label}\"")
    return restored
