"""Minimal stdlib HTML sanitizer for admin-authored rich content.

Keeps a small allowlist of formatting tags and drops every attribute except a
safe href on links. Plain strings (no tag-like sequences) are returned as-is so
normal text is never altered or escaped.
"""

from html import escape
from html.parser import HTMLParser
import re

_ALLOWED_TAGS = frozenset({
    "p", "br", "hr", "strong", "b", "em", "i", "u", "s", "ul", "ol", "li",
    "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "a", "span", "div",
    "table", "thead", "tbody", "tr", "th", "td",
})
_VOID_TAGS = frozenset({"br", "hr"})
_DROP_CONTENT_TAGS = frozenset({"script", "style", "iframe", "object", "embed", "svg", "math", "template", "noscript"})
_SAFE_HREF = re.compile(r"^(https?:|mailto:|tel:|/|#)", re.I)
_TAG_LIKE = re.compile(r"<\s*/?\s*[a-zA-Z!?]")


class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts: list[str] = []
        self._drop_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in _DROP_CONTENT_TAGS:
            self._drop_depth += 1
            return
        if self._drop_depth or tag not in _ALLOWED_TAGS:
            return
        if tag == "a":
            href = ""
            for key, value in attrs:
                if key.lower() == "href" and value:
                    candidate = value.strip()
                    if _SAFE_HREF.match(candidate):
                        href = candidate
            if href:
                self.parts.append(f'<a href="{escape(href, quote=True)}" rel="noopener noreferrer nofollow">')
            else:
                self.parts.append("<a>")
            return
        self.parts.append(f"<{tag}>")

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        if tag in _VOID_TAGS and not self._drop_depth and tag in _ALLOWED_TAGS:
            self.parts.append(f"<{tag}>")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _DROP_CONTENT_TAGS:
            if self._drop_depth:
                self._drop_depth -= 1
            return
        if self._drop_depth or tag not in _ALLOWED_TAGS or tag in _VOID_TAGS:
            return
        self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        if self._drop_depth:
            return
        self.parts.append(data.replace("<", "&lt;").replace(">", "&gt;"))

    def handle_entityref(self, name):
        if not self._drop_depth:
            self.parts.append(f"&{name};")

    def handle_charref(self, name):
        if not self._drop_depth:
            self.parts.append(f"&#{name};")

    def handle_comment(self, data):
        return

    def handle_decl(self, decl):
        return

    def handle_pi(self, data):
        return


def sanitize_html(value):
    if not isinstance(value, str) or "<" not in value:
        return value
    if not _TAG_LIKE.search(value):
        return value
    parser = _Sanitizer()
    parser.feed(value)
    parser.close()
    return "".join(parser.parts).strip()
