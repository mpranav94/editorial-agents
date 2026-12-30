import json
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

DATA = Path(__file__).resolve().parent / "data"


def normalized(url):
    p = urlsplit(url)
    query = sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                   if not k.lower().startswith(("utm_", "fbclid", "gclid")))
    return urlunsplit(("https", p.netloc.lower().removesuffix(":443"),
                       p.path.rstrip("/"), urlencode(query), ""))


def read(name, default):
    file = DATA / name
    return json.loads(file.read_text()) if file.exists() else default


def save(name, value):
    file = DATA / name
    file.parent.mkdir(parents=True, exist_ok=True)
    temp = file.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temp.replace(file)


def merge(records):
    result = {}
    for item in records:
        key = normalized(item["link"])
        old = result.get(key)
        if old:
            sources = old.get("sources", [old["source"]]) + [item["source"]]
            if old["content"] and not item["content"]:
                item = old.copy()
            item["sources"] = list(dict.fromkeys(sources))
        result[key] = item
    return list(result.values())
