from importlib.resources import files


def load_prompt(name: str) -> str:
    return files("skillpath.prompts").joinpath(name).read_text(encoding="utf-8").strip()
