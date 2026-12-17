# Docs site notes (for maintainers and agents)

Kept outside `docs-site/` because that folder is the published mkdocs source.

## Docs site (mkdocs, `docs-site/`)

Styled in the same Field Atlas Blue theme as the tool windows (`docs-site/stylesheets/extra.css`
maps the OAColors tokens onto Material's variables; light + slate). Build locally with the venv in
`%LOCALAPPDATA%\Bainona\docs-venv` (`mkdocs build` / `mkdocs serve`). GitHub Pages is off for this
private repo, so the site is only viewed locally for now.

**Tutorial videos are NOT in git.** pyRevit clones the whole repository (every branch, gh-pages
included) on each install and update, so committed video would land on every office PC. They live
in the release `docs-media` of the PRIVATE repo
[`omarabdelazizeng-sketch/Bainona-EG-media`](https://github.com/omarabdelazizeng-sketch/Bainona-EG-media)
(moved there 2026-12-02 so they stay private when this repo is public) as `<tool>--<file>.mp4`;
`python dev-scripts/fetch_docs_media.py` downloads them (needs `gh` access to that repo) into the
git-ignored `docs-site/assets/videos/<tool>/`. That repo is also the team **video studio**: videos are
MADE there, from its house template and its `bainona-video` Claude skill (Field Atlas Blue intro,
section cards, English captions, real Revit footage on a test copy, one clip per section + full
video). Make or edit tutorial videos in a clone of it, not here. (The old `docs-media` release of
THIS repo was deleted after the move; never upload videos to this repo.)
Posters (`.jpg`) are committed. Embed with raw `<video src="@site/assets/videos/...">` — the hook
`docs-hooks/site_paths.py` makes `@site/` relative per page (the Arabic copy is one folder deeper).
To add a button's videos: upload them to the media repo's `docs-media` release with that naming
(`gh release upload docs-media <files> --repo omarabdelazizeng-sketch/Bainona-EG-media`), then embed. If the site
goes online, deploy with `actions/deploy-pages` (no gh-pages branch) and fetch the videos in CI.
