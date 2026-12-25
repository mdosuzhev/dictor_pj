from functools import partial

from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget)

from .voice import EFFECTS, PRESETS


class Plugins(QFrame):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName('plugins')
        self.setStyleSheet("""
            QFrame#plugins, QScrollArea, QWidget#rack {background: #161b28; border: none;}
            QCheckBox { color: #edf0f7; font-weight: bold; padding: 6px 0; }
            QCheckBox::indicator { width: 15px; height: 15px; background: #34415c;
                                  border: 1px solid #8995b1; border-radius: 5px; }
            QCheckBox::indicator:checked { background: #69d9ac; }
        """)
        self.setMinimumWidth(300)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('Плагины', objectName='recordings-title'))
        self.preset = QComboBox()
        self.preset.addItems(list(PRESETS))
        self.preset.setPlaceholderText('Свои настройки')
        self.preset.setAccessibleName('Набор плагинов')
        self.preset.currentTextChanged.connect(self.apply)
        layout.addWidget(self.preset)
        layout.addWidget(QLabel('Порядок обработки сверху вниз'))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        rack = QWidget(objectName='rack')
        scroll.setWidget(rack)
        layout.addWidget(scroll)
        rows = QVBoxLayout(rack)
        rows.setContentsMargins(0, 0, 6, 0)
        self.switches = {}
        self.sliders = {}
        self.resets = {}
        self.loading = False
        for key, effect in EFFECTS.items():
            switch = QCheckBox(effect.label)
            self.switches[key] = switch
            rows.addWidget(switch)
            controls = QWidget()
            form = QVBoxLayout(controls)
            form.setContentsMargins(6, 0, 0, 6)
            self.sliders[key] = []
            for caption, unit, minimum, maximum, default in effect.controls:
                row = QHBoxLayout()
                row.addWidget(QLabel(caption))
                slider = QSlider(Qt.Orientation.Horizontal)
                slider.setAccessibleName(effect.label + ' ' + caption)
                slider.setRange(minimum, maximum)
                value = QLabel()
                value.setMinimumWidth(58)
                slider.valueChanged.connect(partial(self._display, value, unit))
                slider.setValue(default)
                self._display(value, unit, default)
                slider.valueChanged.connect(self._edited)
                self.sliders[key].append(slider)
                row.addWidget(slider, 1)
                row.addWidget(value)
                form.addLayout(row)
            reset = QPushButton('Сбросить')
            reset.setAccessibleName('Сбросить настройки: ' + effect.label)
            self.resets[key] = reset
            reset.clicked.connect(partial(self.reset, key))
            form.addWidget(reset)
            controls.hide()
            switch.toggled.connect(controls.setVisible)
            switch.toggled.connect(self._edited)
            rows.addWidget(controls)
        rows.addStretch()
        layout.addWidget(QLabel('Во время записи настройки зафиксированы.', wordWrap=True))

    @staticmethod
    def _display(label, unit, value):
        label.setText(f'{value}{unit}')

    def config(self):
        return {key: tuple(s.value() for s in self.sliders[key])
                for key, switch in self.switches.items() if switch.isChecked()}

    def _edited(self):
        if not self.loading:
            self.preset.setCurrentIndex(-1)
            self.changed.emit()

    def reset(self, key, checked=False):
        for slider, spec in zip(self.sliders[key], EFFECTS[key].controls):
            slider.setValue(spec[-1])

    def apply(self, name):
        if name not in PRESETS:
            return
        self.loading = True
        config = PRESETS[name]
        for key, switch in self.switches.items():
            switch.setChecked(key in config)
            self.reset(key)
            for slider, value in zip(self.sliders[key], config.get(key, ())):
                slider.setValue(value)
        self.loading = False
        self.changed.emit()
