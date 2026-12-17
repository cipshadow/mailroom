"""fetch_labelled_messages: pagination, retries, lean fetch modes."""

from kindle_mailroom.core import gmail_client as gc


class _FakeExecute:
    def __init__(self, response, calls=None):
        self._response = response
        self._calls = calls

    def execute(self, num_retries=0):
        if self._calls is not None:
            self._calls.append(num_retries)
        return self._response


class _FakeMessages:
    """Serves labelled refs in pages of `page_size`, plus full messages."""

    def __init__(self, total, page_size):
        self._ids = [f"m{i}" for i in range(total)]
        self._page_size = page_size
        self.list_calls = []
        self.get_calls = []
        self.retries = []

    def list(self, userId, labelIds, maxResults, pageToken=None):
        self.list_calls.append({"maxResults": maxResults, "pageToken": pageToken})
        start = int(pageToken or 0)
        end = min(start + min(maxResults, self._page_size), len(self._ids))
        response = {"messages": [{"id": mid} for mid in self._ids[start:end]]}
        if end < len(self._ids):
            response["nextPageToken"] = str(end)
        return _FakeExecute(response, self.retries)

    def get(self, userId, id, format, metadataHeaders=None):
        self.get_calls.append({"id": id, "format": format, "metadataHeaders": metadataHeaders})
        return _FakeExecute({
            "id": id,
            "threadId": f"t-{id}",
            "payload": {"headers": [
                {"name": "Subject", "value": f"Subject {id}"},
                {"name": "From", "value": "News <n@example.com>"},
            ]},
        }, self.retries)


class _FakeService:
    def __init__(self, messages):
        self._messages = messages

    def users(self):
        return self

    def messages(self):
        return self._messages

    def labels(self):
        return self

    def list(self, userId):
        return _FakeExecute({"labels": [{"id": "L1", "name": "Mailroom/Send next 📤"}]})


def test_limit_zero_pages_through_everything():
    fake = _FakeMessages(total=120, page_size=50)
    service = _FakeService(fake)
    messages = gc.fetch_labelled_messages(service, "Mailroom/Send next 📤",
                                          limit=0, unread_only=False)
    assert len(messages) == 120
    assert len(fake.list_calls) == 3  # 50 + 50 + 20
    assert messages[0].subject == "Subject m0"


def test_positive_limit_stops_early():
    fake = _FakeMessages(total=120, page_size=50)
    service = _FakeService(fake)
    messages = gc.fetch_labelled_messages(service, "Mailroom/Send next 📤",
                                          limit=60, unread_only=False)
    assert len(messages) == 60
    assert len(fake.list_calls) == 2  # 50, then 10 more — never over-fetches
    assert fake.list_calls[1]["maxResults"] == 10


def test_reads_retry_on_rate_limit():
    """Every read passes num_retries so a 403 rateLimitExceeded backs off
    instead of failing the whole fetch."""
    fake = _FakeMessages(total=3, page_size=50)
    gc.fetch_labelled_messages(_FakeService(fake), "Mailroom/Send next 📤",
                               limit=0, unread_only=False)
    assert fake.retries and all(n == gc.API_RETRIES for n in fake.retries)


def test_metadata_only_skips_bodies():
    fake = _FakeMessages(total=2, page_size=50)
    messages = gc.fetch_labelled_messages(_FakeService(fake), "Mailroom/Send next 📤",
                                          limit=0, unread_only=False, metadata_only=True)
    assert [c["format"] for c in fake.get_calls] == ["metadata", "metadata"]
    assert fake.get_calls[0]["metadataHeaders"] == ["Subject", "From", "Date"]
    assert messages[0].subject == "Subject m0"
    assert messages[0].html_body == ""


def test_only_ids_fetches_just_the_selected_messages():
    fake = _FakeMessages(total=10, page_size=50)
    messages = gc.fetch_labelled_messages(_FakeService(fake), "Mailroom/Send next 📤",
                                          limit=0, unread_only=False, only_ids={"m2", "m7"})
    assert [c["id"] for c in fake.get_calls] == ["m2", "m7"]
    assert {m.message_id for m in messages} == {"m2", "m7"}
