from array import array
from math import exp, pi

from .files import RATE


# high pass (Hz), gate threshold, compressor threshold, peak ceiling
PRESETS = {
    'Без обработки': (0, 0, 0, 0),
    'Речь': (80, 0, .25, .94),
    'Шумная комната': (110, .018, .22, .94),
    'Только лимитер': (0, 0, 0, .94),
}


class Voice:
    def __init__(self, preset):
        hz, self.gate, self.threshold, self.ceiling = PRESETS[preset]
        self.hp = exp(-2 * pi * hz / RATE) if hz else 0
        self.last = self.filtered = self.peak = 0.
        self.gain = 1.
        self.release = exp(-1 / (.08 * RATE))
        self.attack = exp(-1 / (.003 * RATE))

    def process(self, samples):
        if not self.ceiling:
            return samples
        result = array('h')
        for sample in samples:
            x = sample / 32768
            if self.hp:
                self.filtered = self.hp * (self.filtered + x - self.last)
                self.last = x
                x = self.filtered
            self.peak = max(abs(x), self.peak * self.release)
            target = 1.
            if self.gate and self.peak < self.gate:
                target = (self.peak / self.gate) ** 2
            elif self.threshold and self.peak > self.threshold:
                target = (self.threshold / self.peak) ** (2 / 3)
            coeff = self.attack if target < self.gain or self.gain < .5 else self.release
            self.gain = target + coeff * (self.gain - target)
            result.append(round(32768 * max(-self.ceiling, min(self.ceiling, x * self.gain))))
        return result
