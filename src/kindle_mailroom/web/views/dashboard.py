"""Dashboard: status, send-now, job progress, delivery history."""

from __future__ import annotations

import threading
import time

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for

from ...config import Config, db_path, epub_dir
from ...core import auth, pipeline
from ...core.epub_build import url_to_epub
from ...core.gmail_client import build_service, fetch_labelled_messages, send_epub_to_kindle
from ...core.store import Store
from ..jobs import JobBusyError, JobRunner
from ..scheduler import is_due

bp = Blueprint("dashboard", __name__)

# Review fetches are serialized and briefly cached: a slow first load used to
# invite repeat clicks, and each one re-walked the whole label in parallel,
# which is how the Gmail per-minute quota got blown.
REVIEW_CACHE_SECONDS = 60
_review_lock = threading.Lock()
_review_cache: dict = {"key": None, "at": 0.0, "messages": None}


def _fetch_for_review(config: Config):
    key = (config.source_label, config.send_limit, config.unread_only)
    with _review_lock:
        cached = _review_cache
        if (cached["key"] == key and cached["messages"] is not None
                and time.monotonic() - cached["at"] < REVIEW_CACHE_SECONDS):
            return list(cached["messages"])
        service = build_service(auth.load_credentials())
        messages = fetch_labelled_messages(
            service, config.source_label, config.send_limit, config.unread_only,
            metadata_only=True,
        )
        _review_cache.update(key=key, at=time.monotonic(), messages=list(messages))
        return messages


def _clear_review_cache() -> None:
    with _review_lock:
        _review_cache.update(key=None, at=0.0, messages=None)


def _runner() -> JobRunner:
    return current_app.extensions["job_runner"]


def _auth_status() -> tuple[bool, str]:
    try:
        auth.load_credentials()
        return True, "Connected"
    except auth.NotAuthenticatedError as exc:
        return False, str(exc)


def _mark_batch_headers(deliveries: list[dict]) -> list[dict]:
    """Flag the first row of each consecutive run sharing a batch_id, so the
    template can show the send timestamp once per job run instead of once
    per row - rows from one "Review & send" run are otherwise indistinguishable
    from unrelated sends at a glance. Rows without a batch_id (sent before
    this tracking existed) always get their own header.

    The list is newest-first, so the row where a batch is first encountered
    is its *last* send, not its first - batch_started_at looks up the
    earliest sent_at in the group instead, so the header reflects when the
    batch began."""
    batch_started_at: dict[str, str] = {}
    for d in deliveries:
        bid = d["batch_id"]
        sent = d["sent_at"] or ""
        if bid is not None and (bid not in batch_started_at or sent < batch_started_at[bid]):
            batch_started_at[bid] = sent

    prev_batch = object()
    for d in deliveries:
        current = d["batch_id"]
        d["show_sent_header"] = current is None or current != prev_batch
        d["batch_started_at"] = batch_started_at.get(current, d["sent_at"])
        prev_batch = current
    return deliveries


@bp.route("/")
def index():
    config = Config.load()
    store = Store(db_path())
    try:
        deliveries = _mark_batch_headers(store.list_deliveries(limit=15))
    finally:
        store.close()
    auth_ok, auth_message = _auth_status()
    runner = _runner()
    return render_template(
        "dashboard.html",
        config=config,
        deliveries=deliveries,
        auth_ok=auth_ok,
        auth_message=auth_message,
        job=runner.current.as_dict() if runner.current else None,
        job_busy=runner.busy,
        schedule_due=is_due(config),
    )


def _send_work(digest_override: bool | None, dry_run: bool, message_ids: set[str] | None = None,
               skip_ids: set[str] | None = None):
    def work(job):
        config = Config.load()
        service = build_service(auth.load_credentials())
        store = Store(db_path())
        try:
            report = pipeline.send_labelled(
                service, store, config,
                digest=digest_override, dry_run=dry_run, message_ids=message_ids,
                skip_ids=skip_ids, progress=job.log_line,
            )
        finally:
            store.close()
        return report.summary()

    return work


@bp.route("/send/review")
def send_review():
    """What "Review & send" fetches, so you can uncheck anything before it
    actually goes - everything defaults checked, so doing nothing here
    behaves exactly like the old immediate-send button."""
    config = Config.load()
    try:
        messages = _fetch_for_review(config)
    except auth.NotAuthenticatedError:
        flash("Connect your Google account first.", "error")
        return redirect(url_for("dashboard.index"))
    except Exception as exc:
        current_app.logger.warning("Could not fetch messages to review", exc_info=True)
        flash(f"Couldn't fetch messages to review ({exc}).", "error")
        return redirect(url_for("dashboard.index"))

    messages.sort(key=lambda m: m.date or "", reverse=True)
    return render_template(
        "send_review.html",
        config=config,
        messages=messages,
        job_busy=_runner().busy,
    )


@bp.route("/send", methods=["POST"])
def send_now():
    digest_override = None
    if request.form.get("mode") == "digest":
        digest_override = True
    elif request.form.get("mode") == "single":
        digest_override = False
    dry_run = bool(request.form.get("dry_run"))

    message_ids = None
    skip_ids = None
    if request.form.get("reviewed"):
        message_ids = set(request.form.getlist("message_id"))
        # Only ids the review page showed can be skipped; anything else in
        # the form is ignored.
        skip_ids = set(request.form.getlist("shown_id")) - message_ids
        if not message_ids and not skip_ids:
            flash("Nothing selected — nothing was sent.", "error")
            return redirect(url_for("dashboard.send_review"))

    try:
        _runner().submit("send", _send_work(digest_override, dry_run, message_ids, skip_ids))
        _clear_review_cache()  # the label is about to change
    except JobBusyError:
        flash("A job is already running — wait for it to finish.", "error")
    return redirect(url_for("dashboard.index"))


@bp.route("/send-test", methods=["POST"])
def send_test():
    def work(job):
        config = Config.load()
        service = build_service(auth.load_credentials())
        job.log_line(f"Sending a test document to {config.kindle_email}...")
        epub_path = url_to_epub(
            "Kindle Mailroom test",
            "<p>If you can read this on your Kindle, everything is set up correctly. "
            "Newsletters you label in Gmail will arrive just like this.</p>",
            "https://github.com/",
            epub_dir(),
        )
        send_epub_to_kindle(service, epub_path, "Kindle Mailroom test",
                            config.gmail_address, config.kindle_email)
        job.log_line("Test sent. It can take a few minutes to appear on the Kindle.")
        job.log_line("If it never arrives, check Amazon's approved sender list (see docs).")
        return "test sent"

    try:
        _runner().submit("test", work)
    except JobBusyError:
        flash("A job is already running — wait for it to finish.", "error")
    return redirect(url_for("dashboard.index"))


@bp.route("/jobs/current")
def current_job():
    runner = _runner()
    if not runner.current:
        return jsonify({"state": "idle"})
    return jsonify(runner.current.as_dict())


@bp.route("/history")
def history():
    store = Store(db_path())
    try:
        deliveries = _mark_batch_headers(store.list_deliveries(limit=500))
    finally:
        store.close()
    return render_template("history.html", deliveries=deliveries, job_busy=_runner().busy,
                           config=Config.load())


@bp.route("/restore", methods=["POST"])
def restore():
    def work(job):
        config = Config.load()
        service = build_service(auth.load_credentials())
        store = Store(db_path())
        try:
            restored = pipeline.restore_sent(service, store, config, progress=job.log_line)
        finally:
            store.close()
        return f"{restored} restored"

    try:
        _runner().submit("restore", work)
        flash(f'Restoring sent messages back to your "{Config.load().source_label}" label…', "ok")
    except JobBusyError:
        flash("A job is already running — wait for it to finish.", "error")
    return redirect(url_for("dashboard.history"))
