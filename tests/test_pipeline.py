"""Pipeline behaviour that touches the user's mailbox.

_skip_thin relabels messages in Gmail, which is a mutation - so it has to
respect dry_run. It previously did not, meaning `send --dry-run` stripped
the source label and marked thin messages read.
"""

from zipfile import ZipFile

import pytest

from kindle_mailroom.config import Config, db_path
from kindle_mailroom.core import pipeline
from kindle_mailroom.core.models import GmailMessage
from kindle_mailroom.core.store import Store

THIN_BODY = "<p>Only a few words here.</p>"
FAT_BODY = "<p>" + " ".join(["word"] * (pipeline.MIN_WORDS + 50)) + "</p>"


def _message(body):
    return GmailMessage(
        message_id="m1",
        thread_id="t1",
        subject="A thin one",
        sender="Someone <news@example.com>",
        date="2026-07-30T10:00:00",
        html_body=body,
    )


def _track_relabels(monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline.gc, "move_to_sent_label", lambda *a, **kw: calls.append(a))
    return calls


def test_dry_run_does_not_relabel_thin_messages(monkeypatch):
    calls = _track_relabels(monkeypatch)
    skipped = pipeline._skip_thin(
        None, Config(), _message(THIN_BODY), lambda _: None, dry_run=True
    )
    assert skipped is True, "a thin message should still be reported as skipped"
    assert calls == [], "dry run must not mutate the mailbox"


def test_real_run_does_relabel_thin_messages(monkeypatch):
    calls = _track_relabels(monkeypatch)
    skipped = pipeline._skip_thin(
        None, Config(), _message(THIN_BODY), lambda _: None, dry_run=False
    )
    assert skipped is True
    assert len(calls) == 1, "outside dry run the message should be moved on"


def test_substantial_messages_are_not_skipped(monkeypatch):
    calls = _track_relabels(monkeypatch)
    skipped = pipeline._skip_thin(
        None, Config(), _message(FAT_BODY), lambda _: None, dry_run=False
    )
    assert skipped is False
    assert calls == [], "a message over the word floor is left alone here"


def test_send_labelled_follows_config_for_limit_and_unread(monkeypatch):
    # limit=None / unread_only=None must fall back to the config values -
    # the web UI and scheduler call send_labelled without either argument.
    seen = {}

    def fake_fetch(service, label, limit, unread_only, **kw):
        seen["limit"], seen["unread_only"] = limit, unread_only
        return []

    monkeypatch.setattr(pipeline.gc, "fetch_labelled_messages", fake_fetch)
    config = Config()
    config.send_limit = 0
    config.unread_only = True
    pipeline.send_labelled(None, None, config, progress=lambda _: None)
    assert seen == {"limit": 0, "unread_only": True}

    # explicit arguments still win over config
    pipeline.send_labelled(None, None, config, limit=3, unread_only=False,
                           progress=lambda _: None)
    assert seen == {"limit": 3, "unread_only": False}


def test_message_ids_restricts_send_to_the_selected_subset(monkeypatch):
    # The dashboard's review screen lets the user uncheck emails before
    # sending - message_ids is how that selection reaches the pipeline.
    # Everything fetch_labelled_messages finds should still be fetched
    # (limit/unread_only are unaffected), but only the selected subset
    # should actually get sent.
    messages = [
        _digest_message("Sender A <a@example.com>", "Post A", "m1"),
        _digest_message("Sender B <b@example.com>", "Post B", "m2"),
        _digest_message("Sender C <c@example.com>", "Post C", "m3"),
    ]
    monkeypatch.setattr(pipeline.gc, "fetch_labelled_messages", lambda *a, **kw: messages)
    monkeypatch.setattr(pipeline.gc, "move_to_sent_label", lambda *a, **kw: None)

    sent_ids = []
    monkeypatch.setattr(
        pipeline.gc, "send_epub_to_kindle",
        lambda service, epub_path, title, from_address, kindle_email: sent_ids.append(title),
    )

    config = Config()
    config.digest = False
    store = Store(db_path())
    try:
        report = pipeline.send_labelled(
            None, store, config, message_ids={"m1", "m3"}, progress=lambda _: None,
        )
    finally:
        store.close()

    assert report.sent == 2
    assert sent_ids == ["Post A", "Post C"], "m2 was left unchecked, so it must not be sent"


def test_message_ids_filter_applies_before_digest_grouping(monkeypatch):
    # The review screen's selection must survive into digest mode too:
    # message_ids filtering happens once, before group_messages_by_sender_week
    # - an unchecked message must not ride along in its sender's digest, and
    # a sender with everything unchecked must produce no digest at all.
    messages = [
        _digest_message("Lenny's Newsletter <lenny@substack.com>", "Checked post", "m1"),
        _digest_message("Lenny's Newsletter <lenny@substack.com>", "Unchecked post", "m2"),
        _digest_message("Platformer <casey@substack.com>", "Fully excluded sender", "m3"),
    ]
    monkeypatch.setattr(pipeline.gc, "fetch_labelled_messages", lambda *a, **kw: messages)
    monkeypatch.setattr(pipeline.gc, "move_to_sent_label", lambda *a, **kw: None)

    sent_titles = []
    monkeypatch.setattr(
        pipeline.gc, "send_epub_to_kindle",
        lambda service, epub_path, title, from_address, kindle_email, **kw: sent_titles.append(title),
    )

    config = Config()
    config.digest = True
    store = Store(db_path())
    try:
        report = pipeline.send_labelled(
            None, store, config, message_ids={"m1"}, progress=lambda _: None,
        )
    finally:
        store.close()

    assert report.sent == 1, "one digest for Lenny's (m1 only); Platformer gets none at all"
    assert sent_titles == ["Lenny's Newsletter - 06 Jul Digest"]


def _digest_message(sender, subject, msg_id):
    return GmailMessage(
        message_id=msg_id, thread_id=msg_id, subject=subject, sender=sender,
        date="2026-07-06T10:00:00", html_body=FAT_BODY,
    )


def test_digest_mode_groups_by_sender_not_domain(monkeypatch, tmp_path):
    # The reported bug, exercised through the real pipeline entry point:
    # two different Substack authors must produce two separate digests,
    # each titled "[name] - dd/m digest", not one combined "Substack" digest.
    messages = [
        _digest_message("Lenny's Newsletter <lenny@substack.com>", "Post A", "m1"),
        _digest_message("Platformer <casey@substack.com>", "Post B", "m2"),
    ]
    monkeypatch.setattr(pipeline.gc, "move_to_sent_label", lambda *a, **kw: None)

    sent_titles = []

    def fake_send(service, epub_path, title, from_address, kindle_email, **kw):
        sent_titles.append(title)
        return "gmail-id"

    monkeypatch.setattr(pipeline.gc, "send_epub_to_kindle", fake_send)

    config = Config()
    config.digest = True
    store = Store(db_path())
    try:
        report = pipeline._send_digest_mode(
            None, store, config, messages, "test-batch", dry_run=False, resend=False,
            progress=lambda _: None,
        )
    finally:
        store.close()

    assert report.sent == 2, "one digest per author, not one combined digest"
    assert sorted(sent_titles) == [
        "Lenny's Newsletter - 06 Jul Digest",
        "Platformer - 06 Jul Digest",
    ]


@pytest.mark.parametrize("dry_run", [False, True])
def test_batch_digest_builds_one_epub_of_selected_new_emails(monkeypatch, dry_run):
    short = _digest_message("Alpha <alpha@example.com>", "Short note", "short")
    short.html_body = THIN_BODY
    short.date = "2026-07-06T09:00:00-03:00"
    older = _digest_message("Beta <beta@example.org>", "Older post", "older")
    older.date = "2026-06-29T10:00:00+00:00"
    same_day = _digest_message("Beta <beta@example.org>", "Morning post", "morning")
    same_day.date = "2026-07-06T13:00:00+02:00"
    excluded = _digest_message("Beta <beta@example.org>", "Unchecked post", "unchecked")
    sent = _digest_message("Beta <beta@example.org>", "Already sent", "sent")
    messages = [short, sent, same_day, older, excluded]
    monkeypatch.setattr(pipeline.gc, "fetch_labelled_messages", lambda *a, **kw: messages)
    relabelled = _track_relabels(monkeypatch)
    deliveries = []
    monkeypatch.setattr(pipeline.gc, "send_epub_to_kindle", lambda *a, **kw: deliveries.append(a[1]))
    skipped = []
    monkeypatch.setattr(pipeline.gc, "skip_messages", lambda service, ids, *a: skipped.extend(ids) or len(ids))

    config = Config(digest=True)
    out_dir = pipeline.epub_dir()
    store = Store(db_path())
    try:
        store.record_sent(sent, out_dir / "previous.epub", config.kindle_email)
        report = pipeline.send_labelled(
            None, store, config, digest="batch", dry_run=dry_run,
            message_ids={"short", "older", "morning", "sent"}, skip_ids={"unchecked"},
            batch_id="2026-07-06T14:00:00+00:00", progress=lambda _: None,
        )
        rows = [r for r in store.list_deliveries() if r["message_id"] != "sent"]
    finally:
        store.close()

    [path] = out_dir.glob("*.epub")
    with ZipFile(path) as book:
        contents = book.read("EPUB/toc.xhtml").decode()
        assert contents.index("Older post") < contents.index("Morning post") < contents.index("Short note")
        assert "Unchecked post" not in contents and "Already sent" not in contents
        assert b"Beta" in book.read("EPUB/article_00.xhtml")
        assert b"Alpha" in book.read("EPUB/article_02.xhtml")
        assert b"Only a few words here." in book.read("EPUB/article_02.xhtml")

    assert report.skipped == 1
    assert report.errors == []
    if dry_run:
        assert report.sent == 0
        assert deliveries == relabelled == skipped == rows == []
    else:
        assert report.sent == 1
        assert deliveries == [path]
        assert [args[1] for args in relabelled] == ["older", "morning", "short"]
        assert skipped == ["unchecked"]
        assert {r["message_id"] for r in rows} == {"short", "older", "morning"}
        assert {r["digest_id"] for r in rows} == {"batch-2026-07-06T14:00:00+00:00"}
        assert {r["batch_id"] for r in rows} == {"2026-07-06T14:00:00+00:00"}


def test_batch_digest_label_failure_does_not_cause_duplicate_delivery(monkeypatch):
    messages = [_digest_message("Sender", msg_id, msg_id) for msg_id in ("m1", "m2")]
    monkeypatch.setattr(pipeline.gc, "fetch_labelled_messages", lambda *a, **kw: messages)
    sends = []
    monkeypatch.setattr(pipeline.gc, "send_epub_to_kindle", lambda *a, **kw: sends.append(a[1]))

    def relabel(service, message_id, *args):
        if message_id == "m1":
            raise RuntimeError("could not relabel")

    monkeypatch.setattr(pipeline.gc, "move_to_sent_label", relabel)
    store = Store(db_path())
    try:
        first = pipeline.send_labelled(None, store, Config(), digest="batch", progress=lambda _: None)
        retry = pipeline.send_labelled(None, store, Config(), digest="batch", progress=lambda _: None)
    finally:
        store.close()

    assert first.sent == 1 and len(first.errors) == 1
    assert retry.sent == 0 and retry.skipped == 2
    assert len(sends) == 1


def test_skip_ids_move_to_skipped_label_and_are_not_sent(monkeypatch):
    messages = [_digest_message("Sender A <a@example.com>", "Post A", "m1")]
    monkeypatch.setattr(pipeline.gc, "fetch_labelled_messages", lambda *a, **kw: messages)
    monkeypatch.setattr(pipeline.gc, "move_to_sent_label", lambda *a, **kw: None)
    monkeypatch.setattr(pipeline.gc, "send_epub_to_kindle", lambda *a, **kw: "id")
    skipped = []
    monkeypatch.setattr(pipeline.gc, "skip_messages",
                        lambda service, ids, src, dst: skipped.append((list(ids), src, dst)) or len(ids))

    config = Config()
    store = Store(db_path())
    try:
        report = pipeline.send_labelled(None, store, config, message_ids={"m1"},
                                        skip_ids={"m2", "m3"}, progress=lambda _: None)
    finally:
        store.close()
    assert report.sent == 1
    assert skipped == [(["m2", "m3"], config.source_label, "Mailroom/Skipped")]


def test_skip_only_run_sends_nothing(monkeypatch):
    fetched = []
    monkeypatch.setattr(pipeline.gc, "fetch_labelled_messages",
                        lambda *a, **kw: fetched.append(1) or [])
    skipped = []
    monkeypatch.setattr(pipeline.gc, "skip_messages",
                        lambda service, ids, src, dst: skipped.extend(ids) or len(ids))
    report = pipeline.send_labelled(None, None, Config(), message_ids=set(),
                                    skip_ids={"m1"}, progress=lambda _: None)
    assert skipped == ["m1"]
    assert report.sent == 0


def test_dry_run_does_not_skip(monkeypatch):
    monkeypatch.setattr(pipeline.gc, "fetch_labelled_messages", lambda *a, **kw: [])

    def boom(*a, **kw):
        raise AssertionError("dry run must not touch Gmail labels")

    monkeypatch.setattr(pipeline.gc, "skip_messages", boom)
    pipeline.send_labelled(None, None, Config(), dry_run=True, message_ids=set(),
                           skip_ids={"m1"}, progress=lambda _: None)
