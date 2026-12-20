import importlib

__all__ = [
    "config",
    "AastraEngine",
    "AastraBrain",
    "AastraVoice",
    "ToolRegistry",
    "build_default_registry",
    "LANGUAGE_LABELS",
]

_EXPORTS = {
    "config": (".config", None),
    "AastraEngine": (".engine", "AastraEngine"),
    "AastraBrain": (".brain", "AastraBrain"),
    "AastraVoice": (".voice", "AastraVoice"),
    "ToolRegistry": (".tools", "ToolRegistry"),
    "build_default_registry": (".tools", "build_default_registry"),
    "LANGUAGE_LABELS": (".voice", "LANGUAGE_LABELS"),
}


def __getattr__(name: str):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = _EXPORTS[name]
    mod = importlib.import_module(mod_name, __name__)
    return mod if attr_name is None else getattr(mod, attr_name)