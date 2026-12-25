"""Built-in effects API v1. Mono float64 blocks, 48 kHz, one instance per take.

The registry fixes processing order. Only the first stage may buffer samples.
Each stage implements process(block) and optionally finish() for the tail.
"""
from array import array
from dataclasses import dataclass
from math import cos, exp, pi, sin, sqrt

import numpy as np

from .files import RATE


class Denoise:
    """50% overlap-add Wiener-style suppression with a moving noise floor."""
    hop = 480

    def __init__(self, strength):
        self.strength = strength / 100
        self.window = np.sqrt(np.hanning(2 * self.hop + 1)[:-1])
        self.previous = np.zeros(self.hop)
        self.tail = np.zeros(self.hop)
        self.pending = np.empty(0)
        self.noise = None
        self.gain = 1.
        self.remaining = 0

    def _frame(self, block):
        spectrum = np.fft.rfft(np.concatenate((self.previous, block)) * self.window)
        self.previous = block.copy()
        power = abs(spectrum) ** 2
        if self.noise is None:
            self.noise = np.minimum(power, np.median(power) * 2)
        # Track quiet bins faster than strong harmonics. Cap growth during speech.
        # Exclude narrow voiced peaks from the background estimate.
        bands = np.lib.stride_tricks.sliding_window_view(np.pad(power, 8, mode='reflect'), 17)
        floor = np.median(bands, axis=1)
        delta = np.minimum(power, floor * 2) - self.noise
        delta = np.where(power > 8 * floor, 0., delta)
        self.noise += np.where(delta < 0, .12, .035) * delta
        suppression = np.minimum(1., 2.2 * self.noise / (power + 1e-12))
        target = 1 - self.strength * np.convolve(suppression, [.2, .6, .2], 'same')
        self.gain = .55 * self.gain + .45 * target
        frame = np.fft.irfft(spectrum * self.gain) * self.window
        result = self.tail + frame[:self.hop]
        self.tail = frame[self.hop:]
        return result

    def process(self, block):
        self.remaining += len(block)
        data = np.concatenate((self.pending, block))
        end = len(data) // self.hop * self.hop
        self.pending = data[end:].copy()
        chunks = []
        for i in range(0, end, self.hop):
            first = self.noise is None
            output = self._frame(data[i:i+self.hop])
            if not first:
                chunks.append(output)
                self.remaining -= self.hop
        return np.concatenate(chunks) if chunks else np.empty(0)

    def finish(self):
        count = self.remaining
        return self.process(np.zeros(self.hop * 2))[:count]


class Biquad:
    """RBJ high-pass, shelving and peaking filters, transposed direct form II."""
    def __init__(self, hz, kind='hp', db=0):
        w = 2 * pi * hz / RATE
        c, s = cos(w), sin(w)
        a = 10 ** (db / 40)
        alpha = s / sqrt(2)
        if kind == 'hp':
            b = ((1+c)/2, -1-c, (1+c)/2)
            d = (1+alpha, -2*c, 1-alpha)
        elif kind == 'mid':
            b = (1+alpha*a, -2*c, 1-alpha*a)
            d = (1+alpha/a, -2*c, 1-alpha/a)
        else:
            sign = 1 if kind == 'high' else -1
            p, m, t = a+1, a-1, 2*sqrt(a)*alpha
            u, v = p+sign*m*c, p-sign*m*c
            b = (a*(u+t), -2*a*(c*p+sign*m), a*(u-t))
            d = (v+t, -2*(c*p-sign*m), v-t)
        self.coeff = tuple(x/d[0] for x in (*b, *d[1:]))
        self.z1 = self.z2 = 0.

    def process(self, block):
        b0, b1, b2, a1, a2 = self.coeff
        z1, z2 = self.z1, self.z2
        for i, x in enumerate(block.tolist()):
            y = b0*x + z1
            z1, z2 = b1*x - a1*y + z2, b2*x - a2*y
            block[i] = y
        self.z1, self.z2 = z1, z2
        return block


class Equalizer:
    def __init__(self, low, mid, high):
        self.filters = [Biquad(hz, kind, db) for hz, kind, db in
                        [(180, 'low', low), (1200, 'mid', mid), (5000, 'high', high)] if db]

    def process(self, block):
        for stage in self.filters:
            stage.process(block)
        return block


class Dynamics:
    def __init__(self, threshold, ratio=None):
        self.threshold = 10 ** (threshold / 20)
        self.ratio = ratio
        self.peak = 0.
        self.gain = 1. if ratio else 0.
        self.release = exp(-1 / (.08 * RATE))
        self.attack = exp(-1 / (.003 * RATE))

    def process(self, block):
        for i, x in enumerate(block.tolist()):
            self.peak = max(abs(x), self.peak * self.release)
            if self.ratio:
                target = max(1., self.peak / self.threshold) ** (1/self.ratio - 1)
            else:
                target = min(1., self.peak / self.threshold) ** 2
            fast = (target < self.gain) if self.ratio else (target > self.gain)
            self.gain = target + (self.attack if fast else self.release) * (self.gain - target)
            block[i] = x * self.gain
        return block


class Limiter:
    def __init__(self, db):
        self.limit = 10 ** (db / 20)

    def process(self, block):
        return np.clip(block, -self.limit, self.limit)


@dataclass(frozen=True)
class Effect:
    label: str
    factory: type
    # (caption, unit, minimum, maximum, default)
    controls: tuple


EFFECTS = {
    'noise': Effect('Шумоподавление', Denoise, (('Сила', '%', 0, 95, 70),)),
    'hp': Effect('Срез низких частот', Biquad, (('Частота', ' Гц', 40, 200, 80),)),
    'gate': Effect('Гейт', Dynamics, (('Порог', ' дБ', -70, -20, -35),)),
    'eq': Effect('Эквалайзер', Equalizer, tuple((band, ' дБ', -12, 12, 0) for band in
                                             ('Низкие', 'Средние', 'Высокие'))),
    'comp': Effect('Компрессор', Dynamics, (('Порог', ' дБ', -36, -3, -12),
                                          ('Сжатие', ':1', 1, 10, 3))),
    'limit': Effect('Лимитер', Limiter, (('Потолок', ' дБ', -12, 0, -1),)),
}
PRESETS = {
    'Без обработки': {},
    'Речь': {'hp': (80,), 'comp': (-12, 3), 'limit': (-1,)},
    'Шумная комната': {'noise': (75,), 'hp': (110,), 'gate': (-35,),
                       'comp': (-13, 3), 'limit': (-1,)},
    'Студия · чистая речь': {'hp': (75,), 'eq': (-1, 1, 2), 'comp': (-15, 2), 'limit': (-2,)},
    'Разговор · несколько голосов': {'noise': (25,), 'hp': (65,), 'comp': (-18, 2), 'limit': (-2,)},
    'Подкаст · диктор': {'hp': (70,), 'eq': (2, 1, 1), 'comp': (-16, 3), 'limit': (-1,)},
    'Мягкая обработка': {'hp': (55,), 'comp': (-9, 2), 'limit': (-1,)},
    'Только лимитер': {'limit': (-1,)},
}


class Voice:
    def __init__(self, preset):
        config = PRESETS[preset] if isinstance(preset, str) else preset
        self.chain = [effect.factory(*config[key]) for key, effect in EFFECTS.items()
                      if key in config]

    @staticmethod
    def _render(block, chain):
        for effect in chain:
            block = effect.process(block)
        result = array('h')
        result.frombytes(np.clip(np.rint(block * 32768), -32768, 32767).astype('int16').tobytes())
        return result

    def process(self, samples):
        if not self.chain:
            return samples
        return self._render(np.frombuffer(samples, dtype='int16') / 32768., self.chain)

    def finish(self):
        if self.chain and hasattr(self.chain[0], 'finish'):
            return self._render(self.chain[0].finish(), self.chain[1:])
        return array('h')

