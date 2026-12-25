import io
import zipfile

from bs4 import BeautifulSoup
from PIL import Image

from kindle_mailroom.core import epub_build
from kindle_mailroom.core.models import GmailMessage
from kindle_mailroom.core.sanitize import sanitize_html


def test_reading_copy_preserves_editorial_text():
    source = """
    <h1>A <img alt="B" src="https://example.org/b.png">ook</h1>
    <h2><span>1</span><span>Signal</span></h2>
    <p>Funding&nbsp;news<sup><a href="#fn1">1</a></sup> and x<sup>2</sup></p>
    <div class="footnote">Citation</div>
    <p>New on our website:</p><ul><li><a href="/blog">More posts</a></li></ul>
    <p>Sponsored by Acme</p><hr>
    <p>Keep this <a href="https://example.org">source</a>.</p>
    <p>You're currently a free subscriber</p><a>Unsubscribe</a>
    """
    s = BeautifulSoup(sanitize_html(source), "lxml")
    assert s.h1.text == "A Book"
    assert s.h2.text == "1. Signal"
    assert " ".join(s.text.split()) == "A Book 1. Signal Funding news and x2 Keep this source."
    assert s.a["href"] == "https://example.org"


def test_navigation_and_late_images(tmp_path, monkeypatch):
    raw = io.BytesIO()
    Image.new("RGB", (800, 800), "white").save(raw, "PNG")
    monkeypatch.setattr(epub_build, "DIGEST_IMAGE_BUDGET", 6000)
    monkeypatch.setattr(epub_build, "fetch_image", lambda url, i, w, h: (
        f"images/{i}.png", "image/png", raw.getvalue(), 800, 800))
    body = '<h2>Signal</h2><img src="https://example.org/chart">'
    messages = [GmailMessage(str(i), "", f"Essay {i}", "Writer", "", body) for i in range(2)]
    path = epub_build.messages_to_batch_digest_epub(messages, "Issue", "test", tmp_path)
    with zipfile.ZipFile(path) as book:
        for i in range(2):
            file = f"article_{i:02}.xhtml"
            chapter = BeautifulSoup(book.read("EPUB/" + file), "xml")
            assert book.read("EPUB/" + chapter.img["src"])
            assert chapter.select_one('a[href="toc.xhtml"]')
            assert file.encode() in book.read("EPUB/toc.xhtml")
            for nav in ("nav.xhtml", "toc.ncx"):
                assert (file + "#" + chapter.h2["id"]).encode() in book.read("EPUB/" + nav)
