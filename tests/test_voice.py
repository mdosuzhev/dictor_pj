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
