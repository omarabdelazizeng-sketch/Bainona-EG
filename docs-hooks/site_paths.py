"""mkdocs hook: resolve "@site/..." in raw HTML attributes to a path relative to the page.

mkdocs rewrites relative links written in Markdown, but not the src/poster of a raw
<video> tag. The Arabic build (mkdocs-static-i18n) serves the same page one folder
deeper (/ar/...), so a hard-coded "../../../assets" breaks there. Write
src="@site/assets/..." in the page and this hook makes it relative for each build.
"""
import re

from mkdocs.utils import get_relative_url

_SITE_ATTR = re.compile(r'(\s(?:src|poster|href)=")@site/([^"]*)"')


def on_page_content(html, page, config, files):
    def _resolve(match):
        return '{0}{1}"'.format(match.group(1), get_relative_url(match.group(2), page.url))
    return _SITE_ATTR.sub(_resolve, html)
