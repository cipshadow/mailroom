"""Recognize email-specific markup before the sanitizer removes its attributes."""

import re

from bs4 import BeautifulSoup

_CHROME = """
.preview-text, .quill-button, .email-body-container .graphic-header, .email-ufi-2-top,
.email-ufi-2-bottom, .email-footer, .email-body-footer, .post-feedback,
.view-in-browser, .holiday-upsell, .post-cta, .subscribe-widget,
.subscription-widget-wrap, .subscription-benefits, .paywall-cta,
.paywall-title, .paywall-subtitle, .cw-sb, .logo-img, .sponsor, .sponsored,
.advertisement, .footnote, .footnotes, .footnote-anchor-email,
[role="doc-noteref"], [role="doc-endnotes"], a[href^="#fn"], sup[id^="fnref"]
"""
_BUTTON = re.compile(
    r"(?:(?:view|read|open)(?: this)?(?: email| newsletter| post)? in (?:your |a |the )?(?:browser|app)"
    r"|unsubscribe|manage (?:your )?(?:preferences|subscription)|subscribed?|upgrade to paid"
    r"|renew (?:your )?subscription|gift (?:this|a) subscription|send a gift|give a gift"
    r"|start free trial|save for later|share|share this post|read in app|leave a comment)[.!]?", re.I
)
_PROMO = re.compile(
    r"^(?:you received this email because|you[’']re (?:currently )?a free subscriber"
    r"|your subscription to .* is set to expire|was this newsletter forwarded to you"
    r"|for sponsorship opportunities|everyone[’']s a builder now.*Every All Access"
    r"|(?:reminder: )?(?:we[’']ve extended|we extended|our) (?:our )?holiday sale"
    r"|if you’re finding this newsletter valuable|forwarded this email\?"
    r"|still looking for a Christmas gift|give Uncharted Territories|send the gift of"
    r"|[.]{3} so please, share this post widely|subscribe to Pivotal and share|unlock all 25 talks"
    r"|join Mike’s evals camp"
    r"|P[.]S[.] Haven’t tried Monologue|for more from Melissa and Johnathan, subscribe"
    r"|👋 Hey there, I[’']m Lenny|P[.]S[.] Get a full free year of|stop explaining AI to your team"
    r"|©\s*20\d\d.*(?:unsubscribe|all rights reserved))", re.I
)


def curate(soup: BeautifulSoup) -> None:
    posts = soup.select(".email-body-container .post.typography")
    if (len(posts) == 2 and posts[0].select_one(".post-header")
            and posts[1].select_one(".body.markup") and soup.body):
        for post in posts:
            post.extract()
        soup.body.clear()
        soup.body.extend(posts)
    elif len(posts) == 1 and posts[0].select_one(".body.markup") and soup.body:
        post = posts[0].extract()
        soup.body.clear()
        soup.body.append(post)
    if posts:
        for tag in soup.select(".preview, .footer, .post-meta, .paywall"):
            tag.decompose()
    for tag in soup.select(_CHROME):
        tag.decompose()

    for block in soup.select("center, p, footer, div"):
        if block.parent and block.a and re.fullmatch(
            r"(?:subscribe\s*[·|]\s*)?unsubscribe(?: from this list)?[.]?",
            block.get_text(" ", strip=True), re.I
        ):
            block.decompose()
    for p in soup.select("p, td, em"):
        if not p.parent or (p.name == "td" and p.find(["p", "table", "h1", "h2"])):
            continue
        text = " ".join(p.get_text(" ", strip=True).split())
        if re.match(r"^(?:Was today’s daily brief worth|You received this email because)", text, re.I):
            table = p.find_parent("table")
            if table and len(table.get_text(strip=True)) < 350 and not table.find(["h1", "h2"]):
                table.decompose()
                continue
        if p.name == "em" and text.endswith("To read more essays like this, subscribe to"):
            follow = p.find_next_siblings(limit=3)
            if follow and follow[0].get_text(" ", strip=True).startswith("Every and follow us"):
                p.string = text.split("To read more")[0].strip()
                for part in follow:
                    if part.name != "em":
                        break
                    part.decompose()
                continue
        if len(text) < 600 and re.search(r"To read more (?:essays|issues) like this, subscribe to Every", text):
            bio = text.split("To read more")[0].strip()
            if bio:
                p.string = bio.replace(" .", ".")
            else:
                p.decompose()

    for title in soup.select("h1, h2, h3, h4"):
        for letter in title.select("img[alt]"):
            if re.fullmatch("[a-zA-Z]", letter["alt"]):
                letter.replace_with(letter["alt"])
        parts = title.find_all("span", recursive=False)
        if len(parts) == 2 and parts[0].get_text(strip=True).isdigit():
            title.string = parts[0].get_text(strip=True) + ". " + parts[1].get_text(strip=True)
        if title.name == "h1" and not title.img:
            title.string = " ".join(title.get_text().split())

    for tag in soup.select("p, h2, h3, h4, div, td, a, li, sup"):
        if not tag.parent:
            continue
        if tag.name in ("div", "td") and tag.find(["p", "table", "div", "h1", "h2"]):
            continue
        text = " ".join(tag.get_text(" ", strip=True).split())
        if tag.name == "sup" and re.fullmatch(r"\[?\d+\]?", text) and tag.a:
            tag.decompose()
        elif re.fullmatch(r"New on (?:Every|our website|the site):?", text, re.I):
            links = tag.find_next_sibling()
            if links and links.name in ("table", "ul", "ol") and links.a:
                links.decompose()
            tag.decompose()
        elif re.match(r"^(Sponsored by |A quick word from my wonderful sponsors)", text):
            following = tag.find_next_siblings(limit=4)
            if any(t.name == "hr" for t in following):
                for sibling in following:
                    if sibling.name != "p" or not sibling.a:
                        break
                    sibling.decompose()
            tag.decompose()
        elif _BUTTON.fullmatch(text) or (tag.name != "a" and _PROMO.match(text)):
            tag.decompose()
