"""Opening an XGBoost model that was saved on another operating system.

A pickled XGBoost model holds two things: "Model" (the trees: the trained model itself) and "Config"
(run-time settings, including the state of the random generator used during training). That random state is
written as text in a form that depends on the operating system, so a model pickled on Linux or macOS is
refused on Windows with "input stream corrupted", although the file is intact.

When, and only when, XGBoost refuses the pickle, the original bytes of the "Model" part are handed to
XGBoost unchanged. The trees, their thresholds and their leaf values are exactly the ones that were saved;
nothing is re-trained or edited. Only the training-time random state is left out: it plays no part in a prediction.
"""
import struct

import numpy as np

_NUM = {b"i": (">b", 1), b"U": (">B", 1), b"I": (">h", 2), b"l": (">i", 4), b"L": (">q", 8), b"d": (">f", 4), b"D": (">d", 8)}
_NP = {b"i": ">i1", b"U": ">u1", b"I": ">i2", b"l": ">i4", b"L": ">i8", b"d": ">f4", b"D": ">f8"}


def _num(buf, pos, t):
    fmt, n = _NUM[t]
    return struct.unpack(fmt, buf[pos:pos + n])[0], pos + n


def _str(buf, pos):
    n, pos = _num(buf, pos + 1, buf[pos:pos + 1])
    return bytes(buf[pos:pos + n]).decode("utf-8"), pos + n


def read(buf, pos=0):
    """Reads one UBJSON value (the format XGBoost stores models in). Returns (value, position after it). Data only: nothing is executed."""
    t = buf[pos:pos + 1]
    pos += 1
    if t in _NUM:
        return _num(buf, pos, t)
    if t == b"S":
        return _str(buf, pos)
    if t in (b"T", b"F", b"Z"):
        return {b"T": True, b"F": False, b"Z": None}[t], pos
    if t == b"C":
        return chr(buf[pos]), pos + 1
    if t == b"{":
        out = {}
        while buf[pos:pos + 1] != b"}":
            key, pos = _str(buf, pos)
            out[key], pos = read(buf, pos)
        return out, pos + 1
    if t == b"[":
        if buf[pos:pos + 1] == b"$":                      # typed array: [$ type # count, then raw numbers
            et = buf[pos + 1:pos + 2]
            n, pos = _num(buf, pos + 4, buf[pos + 3:pos + 4])
            size = _NUM[et][1]
            return np.frombuffer(bytes(buf[pos:pos + n * size]), dtype=_NP[et]), pos + n * size
        if buf[pos:pos + 1] == b"#":
            n, pos = _num(buf, pos + 2, buf[pos + 1:pos + 2])
            out = []
            for _ in range(n):
                v, pos = read(buf, pos)
                out.append(v)
            return out, pos
        out = []
        while buf[pos:pos + 1] != b"]":
            v, pos = read(buf, pos)
            out.append(v)
        return out, pos + 1
    raise ValueError(f"not a UBJSON value at byte {pos - 1}")


def model_part(buf: bytes) -> bytes:
    """The untouched bytes of the "Model" entry of a pickled booster {"Config": ..., "Model": ...}."""
    if buf[:1] != b"{":
        raise ValueError("not a UBJSON booster")
    pos = 1
    while buf[pos:pos + 1] != b"}":
        key, pos = _str(buf, pos)
        _, end = read(buf, pos)
        if key == "Model":
            return bytes(buf[pos:end])
        pos = end
    raise ValueError("no Model entry in the pickled booster")


def install() -> None:
    """Makes XGBoost fall back to the saved trees when it cannot read a pickle made on another system."""
    import xgboost as xgb

    original = xgb.Booster.__setstate__
    if getattr(original, "_cross_platform", False):
        return

    def setstate(self, state):
        raw = bytes(state["handle"]) if state.get("handle") is not None else None
        try:
            original(self, state)
        except xgb.core.XGBoostError:
            if raw is None:
                raise
            fresh = xgb.Booster()
            fresh.load_model(bytearray(model_part(raw)))       # same trees, byte for byte
            state = dict(state)
            state["handle"], fresh.handle = fresh.handle, None  # hand the loaded model over to this object
            self.__dict__.update(state)
            self.__dict__["_loaded_from_model_part"] = True

    setstate._cross_platform = True
    xgb.Booster.__setstate__ = setstate
