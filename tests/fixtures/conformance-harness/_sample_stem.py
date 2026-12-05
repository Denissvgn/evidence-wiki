"""A small stem for the conformance harness self-tests. It ships nowhere."""

from dataclasses import dataclass, field

LIMIT = 3


class SampleError(ValueError):
    """The stem's refusal: a reason code, with a machine-readable detail and a note."""

    def __init__(self, reason, detail=None):
        super().__init__(reason)
        self.detail = detail
        if detail is not None:
            self.add_note(f"detail: {detail}")


@dataclass
class Counter:
    count: int = 0
    note: str = field(default="", init=False)

    def bump(self, amount=1):
        self.count += amount
        if self.count > LIMIT:
            raise SampleError("sample_limit", {"limit": LIMIT})
        return self.count

    def peek(self):
        return self.count


class Plain:
    def run(self):
        return 1


def double(value):
    if type(value) is not int:
        raise SampleError("sample_int_required")
    return value * 2


def small(value):
    """A negative fraction is refused twice over: it is not an int, and it is below zero."""
    if type(value) is not int or value < 0:
        raise SampleError("sample_small_required")
    if value > LIMIT:
        raise SampleError("sample_small_required")
    return value


def append_one(items):
    items.append(1)


def explain(key):
    try:
        return {"a": 1}[key]
    except KeyError:
        raise SampleError("sample_missing") from None


def sign(value):
    if value > 0:
        return 1
    if value < 0:
        return -1
    if value == 0:
        return 0
    return None


def hidden():
    class Hidden(Exception):
        pass

    raise Hidden("sample_hidden")


_SIBLINGS = {}


def _sibling(stem):
    if stem not in _SIBLINGS:
        import runpy
        from pathlib import Path

        _SIBLINGS[stem] = runpy.run_path(str(Path(__file__).with_name(f"{stem}.py")))
    return _SIBLINGS[stem]


def shout(text):
    return _sibling("_sample_sibling")["shout"](text)


def labels(**details):
    return list(details)


def note(path, text):
    if type(text) is not str:
        raise SampleError("sample_text")
    with open(path, "w", encoding="utf-8") as stream:
        stream.write(text)
