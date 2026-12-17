from pathlib import Path
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[1]
PAGES = ROOT / ".github" / "pages"
INSTALLER = "https://erigold.github.io/gh3-ns-installer/"


def test_pages_redirect_matches_canonical_url_and_fallback_link() -> None:
    assert {path.name for path in PAGES.iterdir()} == {"index.html"}
    html = ElementTree.parse(PAGES / "index.html")
    refresh = html.find("head/meta[@http-equiv='refresh']")
    canonical = html.find("head/link[@rel='canonical']")
    fallback = html.find("body/p/a")
    assert refresh is not None and refresh.get("content") == f"0; url={INSTALLER}"
    assert canonical is not None and canonical.get("href") == INSTALLER
    assert fallback is not None and fallback.get("href") == INSTALLER


def test_github_pages_workflow_is_manual_and_verified() -> None:
    workflow = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch:" in workflow
    assert "push:" not in workflow
    assert "path: .github/pages" in workflow
    assert "bash tools/check_no_game_content.sh .github/pages" in workflow
    assert "tests/test_pages_redirect.py" in workflow
    assert "actions/deploy-pages@v4" in workflow
