"""Model settings shared by the editorial project."""
import os

from dotenv import load_dotenv
from langchain_openrouter import ChatOpenRouter


def get_model(schema=None, *, max_tokens=2500):
    load_dotenv()
    if not os.getenv("OPENROUTER_API_KEY"):
        raise SystemExit("Add OPENROUTER_API_KEY to .env and try again.")

    options = {}
    if schema:
        options["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": schema.get("title", "shortlist"), "strict": True, "schema": schema},
        }

    return ChatOpenRouter(
        model="openai/gpt-4.1-mini",
        max_tokens=max_tokens,
        max_retries=0,
        timeout=90000,
        model_kwargs=options,
    )
