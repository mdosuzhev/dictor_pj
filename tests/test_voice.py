from array import array
from collections import deque
from math import sin, pi
import unittest

from dictor.audio import Monitor, Recording
from dictor.voice import Voice


class VoiceTests(unittest.TestCase):
    def tone(self, level):
        return array('h', (int(level * sin(i * pi / 24)) for i in range(12000)))

    def test_processing(self):
        loud = self.tone(32767)
        self.assertIs(Voice('Без обработки').process(loud), loud)
        self.assertLess(max(Voice('Только лимитер').process(loud)), 31000)
        speech = Voice('Речь')
        self.assertLess(max(speech.process(loud)[-1000:]), 18000)
        self.assertLess(abs(speech.process(array('h', [2000]*2000))[-1]), 2)
        quiet = self.tone(120)
        self.assertLess(max(Voice('Шумная комната').process(quiet)[-1000:]), 10)
        split = Voice('Речь')
        self.assertEqual(split.process(loud[:512]) + split.process(loud[512:]),
                         Voice('Речь').process(loud))

    def test_output_is_independent(self):
        monitor = Monitor()
        monitor.device = True
        monitor.queue = deque(maxlen=3)
        stream = monitor._stream()
        next(stream)
        self.assertEqual(stream.send(10), bytes(20))
        rec = Recording(None, None, None, '', monitor=monitor)
        import io
        writer = io.BytesIO()
        data = array('h', [1000, -1000, 500])
        rec._write(writer, data)
        self.assertEqual(stream.send(2), array('h', [200, -200]).tobytes())
        monitor.volume = 0
        self.assertEqual(stream.send(2), bytes(4))
        self.assertEqual(writer.getvalue(), data.tobytes())

    def test_eq_bands(self):
        import numpy as np
        for index, freq in enumerate((50, 1200, 12000)):
            source = (3000 * np.sin(2*np.pi*freq*np.arange(24000)/48000)).astype('int16')
            for db in (6, -6):
                bands = [0, 0, 0]
                bands[index] = db
                out = Voice({'eq': bands}).process(source)
                gain = np.std(out[12000:]) / np.std(source[12000:])
                self.assertAlmostEqual(20*np.log10(gain), db, delta=.35)
            self.assertEqual(Voice({'eq': (0, 0, 0)}).process(source).tobytes(), source.tobytes())

    def test_noise_during_voiced_signal(self):
        import numpy as np
        x = np.arange(96000)
        clean = 5500*np.sin(2*np.pi*300*x/48000) + 2500*np.sin(2*np.pi*900*x/48000)
        clean[:24000] = 0
        mix = (clean + np.random.default_rng(5).normal(0, 700, len(x))).astype('int16')
        voice = Voice({'noise': (80,)})
        output = array('h')
        for i in range(0, len(mix), 317):
            output.extend(voice.process(mix[i:i+317]))
        output.extend(voice.finish())
        self.assertEqual(len(output), len(mix))
        self.assertLess(np.std((output - clean)[48000:]), 500)
        self.assertGreater(np.std(output[48000:]), .9*np.std(clean[48000:]))

    def test_tail_and_block_boundaries(self):
        for count in (1, 479, 480, 481, 9000):
            data = self.tone(2000)[:count]
            voice = Voice({'noise': (0,)})
            self.assertEqual(voice.process(data) + voice.finish(), data)
