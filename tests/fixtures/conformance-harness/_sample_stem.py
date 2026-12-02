"""A small stem for the conformance harness self-tests. It ships nowhere."""

from dataclasses import dataclass, field

LIMIT = 3


class SampleError(ValueError):
    """The stem's refusal."""


@dataclass
class Counter:
    count: int = 0
    note: str = field(default="", init=False)

    def bump(self, amount=1):
        self.count += amount
        if self.count > LIMIT:
            raise SampleError("sample_limit")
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


def append_one(items):
    items.append(1)


def explain(key):
    try:
        return {"a": 1}[key]
    except KeyError:
        raise SampleError("sample_missing") from None


def hidden():
    class Hidden(Exception):
        pass

    raise Hidden("sample_hidden")
