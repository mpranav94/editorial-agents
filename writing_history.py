"""Read the Astro blog collection without writing to the website."""
import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv


def get_previous_articles(website_path=None):
    """Use an explicit repository path, WEBSITE_REPO, or ~/personal-website."""
    load_dotenv(Path(__file__).with_name(".env"))
    repo = website_path or os.getenv("WEBSITE_REPO") or "~/personal-website"
    root = Path(repo).expanduser() / "src/content/blog"
    if not root.is_dir():
        raise FileNotFoundError(root)

    articles = []
    for path in sorted(root.rglob("*.md")):
        if path.is_symlink():
            continue
        text = path.read_text(encoding="utf-8-sig").lstrip()
        parts = re.split(r"(?m)^---[ \t]*$", text, maxsplit=2)
        if len(parts) != 3 or parts[0]:
            raise ValueError(f"Missing frontmatter in {path.name}")
        meta = yaml.safe_load(parts[1])
        if meta.get("draft", False) is not False:
            continue
        articles.append({
            "slug": path.relative_to(root).with_suffix("").as_posix(),
            "title": meta["title"],
            "pubDate": str(meta["pubDate"]),
            "description": meta["description"],
            "tags": meta.get("tags", []),
            "draft": False,
            "content": parts[2].removeprefix("\n"),
        })
    return sorted(articles, key=lambda row: row["pubDate"], reverse=True)
