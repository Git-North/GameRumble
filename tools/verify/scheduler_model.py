"""A Python model of the pulse scheduler in src/RumbleBridge.cs (OnFeedback / OnTick), driven by a virtual clock.

Why a model: the scheduler decides how rumble feels on the mouse, and it cannot be unit-tested without a C# toolchain
and a mouse. The model checks the invariants that matter: a game that resends the same level every frame must not
starve the pulses, pulses never come closer than MinGapMs, silence stops output, escalation reacts immediately.

DRIFT TRIPWIRE: a model is only worth something while it matches the code. `SOURCE_MARKERS` lists the statements of
RumbleBridge.cs that the model mirrors. If one of them changes, this check fails: update the model (and the markers).
"""
from __future__ import annotations

import re

from common import read, settings_defaults

SOURCE_MARKERS = [
    "var strength = Math.Max((Int32)left, (Int32)right);",
    "var previous = this._level;",
    "else if (previous == LevelSilent || level > previous)",
    "var sinceLast = Environment.TickCount64 - this._lastPulseMs;",
    "var wait = (Int32)Math.Max(0L, this._settings.MinGapMs - sinceLast);",
    "this._timer.Change(wait, Timeout.Infinite);",
    "this._timer.Change(this.IntervalFor(this._level), Timeout.Infinite);",
    "if (strength < this._settings.MinStrength)",
    "if (strength <= this._settings.WeakMax)",
    "if (strength <= this._settings.MediumMax)",
]


class Settings:
    def __init__(self, defaults):
        number = lambda key: int(defaults[key])
        self.MinStrength = number("MinStrength")
        self.WeakMax = number("WeakMax")
        self.MediumMax = number("MediumMax")
        self.WeakIntervalMs = number("WeakIntervalMs")
        self.MediumIntervalMs = number("MediumIntervalMs")
        self.StrongIntervalMs = number("StrongIntervalMs")
        self.MinGapMs = number("MinGapMs")


class Bridge:
    """Mirror of RumbleBridge: `level`, `last` (last pulse), `due` (when the timer fires next, or None)."""

    def __init__(self, settings):
        self.st = settings
        self.level = 0
        self.last = -10 ** 9          # TickCount64 is large, so the first pulse is never delayed
        self.due = None
        self.pulses = []

    def level_for(self, strength):
        if strength < self.st.MinStrength:
            return 0
        if strength <= self.st.WeakMax:
            return 1
        if strength <= self.st.MediumMax:
            return 2
        return 3

    def interval(self, level):
        return {1: self.st.WeakIntervalMs, 2: self.st.MediumIntervalMs}.get(level, self.st.StrongIntervalMs)

    def feedback(self, left, right, now):                       # OnFeedback
        level = self.level_for(max(left, right))
        previous = self.level
        self.level = level
        if level == 0:
            self.due = None
        elif previous == 0 or level > previous:
            self.due = now + max(0, self.st.MinGapMs - (now - self.last))

    def tick(self, now):                                        # OnTick
        if self.level == 0:
            self.due = None
            return
        self.pulses.append((now, {1: "weak", 2: "medium", 3: "strong"}[self.level]))
        self.last = now
        self.due = now + self.interval(self.level)


def simulate(settings, script, end):
    """script: (time_ms, left, right) feedback events. Returns the bridge after `end` ms of virtual time."""
    bridge = Bridge(settings)
    events = sorted(script)
    index = 0
    while True:
        next_feedback = events[index][0] if index < len(events) else None
        candidates = [t for t in (next_feedback, bridge.due) if t is not None]
        if not candidates:
            break
        now = min(candidates)
        if now > end:
            break
        if next_feedback is not None and now == next_feedback:
            _, left, right = events[index]
            index += 1
            bridge.feedback(left, right, now)
        else:
            bridge.tick(now)
    return bridge


def _gaps(pulses):
    return [b[0] - a[0] for a, b in zip(pulses, pulses[1:])]


def run(root):
    problems = []
    bad = problems.append

    source = re.sub(r"[ \t]+", " ", read(root, "src/RumbleBridge.cs"))
    for marker in SOURCE_MARKERS:
        if re.sub(r"[ \t]+", " ", marker) not in source:
            bad("RumbleBridge.cs no longer contains `%s`: update tools/verify/scheduler_model.py to match, then SOURCE_MARKERS" % marker)

    st = Settings(settings_defaults(root))
    strong, medium, weak = 255, st.WeakMax + 1, 1
    s_int, m_int, w_int, gap = st.StrongIntervalMs, st.MediumIntervalMs, st.WeakIntervalMs, st.MinGapMs

    def check(condition, message):
        if not condition:
            bad("scheduler model: " + message)

    b = simulate(st, [(0, 0, strong)], 1000)
    check(b.pulses and b.pulses[0][0] == 0 and set(_gaps(b.pulses)) == {s_int}, "constant strong rumble must pulse at once, then every %d ms" % s_int)

    b = simulate(st, [(t, 0, strong) for t in range(0, 1000, 16)], 1000)
    check(set(_gaps(b.pulses)) == {s_int}, "a game resending the same level every frame must not reset or starve the timer")

    b = simulate(st, [(0, weak, 0)], 1000)
    check(b.pulses and all(p[1] == "weak" for p in b.pulses) and set(_gaps(b.pulses)) == {w_int}, "constant weak rumble: every %d ms" % w_int)

    b = simulate(st, [(0, 0, strong), (300, 0, 0)], 2000)
    check(b.pulses and max(p[0] for p in b.pulses) < 300, "no pulse may follow the silence")

    b = simulate(st, [(0, weak, 0), (50, 0, strong)], 400)
    check(len(b.pulses) >= 3 and b.pulses[1] == (max(0, gap), "strong") and set(_gaps(b.pulses)[1:]) == {s_int},
          "escalation must pulse as soon as MinGapMs allows, then at the strong interval: %s" % b.pulses[:4])

    b = simulate(st, [(0, 0, strong), (100, weak, 0)], 900)
    levels = [p[1] for p in b.pulses]
    check("weak" in levels and levels.index("weak") > 0 and levels[-1] == "weak", "de-escalation must switch to weak pulses")

    flicker = [(t, 0, strong if (t // 20) % 2 == 0 else 0) for t in range(0, 2000, 20)]
    b = simulate(st, flicker, 2100)
    check(len(b.pulses) > 5 and min(_gaps(b.pulses)) >= gap, "an on/off flicker must never produce pulses closer than MinGapMs")

    jitter = [(t, 0, [weak, medium, strong][(t // 10) % 3]) for t in range(0, 2000, 10)]
    b = simulate(st, jitter, 2100)
    check(min(_gaps(b.pulses)) >= gap, "level jitter must not flood the motor")

    b = simulate(st, [(0, 0, 0), (100, 0, 0)], 1000)
    check(b.pulses == [], "no rumble, no pulses")

    b = simulate(st, [(0, 0, strong), (150, 0, 0), (1000, 0, strong)], 1300)
    check((1000, "strong") in b.pulses, "rumble must resume with an immediate pulse after silence")

    b = simulate(st, [(0, 0, medium)], 300)
    check(b.pulses and b.pulses[0][1] == "medium", "the right (small) motor alone must drive the level")
    return problems
