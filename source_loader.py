import json
from pathlib import Path


def load_sources():

    with Path(__file__).with_name("sources.json").open(encoding="utf-8") as file:

        data = json.load(file)

    return data["approved_sources"]


if __name__ == "__main__":

    sources = load_sources()

    print("Total sources:", len(sources))

    for source in sources:
        print(source["name"])