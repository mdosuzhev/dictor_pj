def stylesheet(dark):
    if dark:
        bg, card, field, hover = '#22211f', '#2d2b28', '#383530', '#49443e'
        ink, muted, line, accent = '#f6efe4', '#c1b8aa', '#56514a', '#e2bb89'
        select, alert, record, on_record = '#594532', '#ffada0', '#e8b48d', '#302218'
    else:
        bg, card, field, hover = '#f4eee4', '#fffaf2', '#fffdf8', '#f4e6d1'
        ink, muted, line, accent = '#352e27', '#6f6356', '#d9cdbd', '#8c572d'
        select, alert, record, on_record = '#eed9ba', '#993526', '#91552f', '#fffaf2'
    return f"""
    QWidget {{ color: {ink}; font-size: 13px; selection-background-color: {select}; selection-color: {ink}; }}
    QWidget#window, QDialog, QMessageBox {{ background: {bg}; }}
    QFrame#console, QFrame#recordings, QFrame#plugins {{
        background: {card}; border: 1px solid {line}; border-radius: 16px; }}
    QLabel#title {{ font-size: 25px; font-weight: 700; }}
    QLabel#recordings-title {{ font-size: 18px; font-weight: 700; }}
    QLabel#clock {{ font-size: 40px; font-weight: 600; }}
    QLabel[muted="true"], QLabel#playback-state, QLabel#state, QLabel#status, QLabel#recordings-empty {{ color: {muted}; }}
    QLabel#status[error="true"], QLabel#state[active="true"] {{ color: {alert}; }}
    QListWidget, QScrollArea, QWidget#rack {{ background: {card}; border: none; }}
    QListWidget::item {{ padding: 8px 6px; border-radius: 7px; }}
    QListWidget::item:hover {{ background: {hover}; }}
    QListWidget::item:selected {{ background: {select}; color: {ink}; }}
    QListWidget::item:selected:focus {{ border: 1px solid {accent}; }}
    QLabel#folder, QPushButton, QComboBox, QLineEdit {{
        background: {field}; border: 1px solid {line}; border-radius: 9px;
        padding: 6px 9px; min-height: 21px; }}
    QPushButton:hover, QComboBox:hover {{ background: {hover}; }}
    QPushButton:focus, QComboBox:focus, QSlider:focus, QCheckBox:focus {{ border: 1px solid {accent}; }}
    QPushButton:checked {{ background: {select}; }}
    QPushButton:disabled, QComboBox:disabled, QCheckBox:disabled {{ color: {muted}; background: {bg}; }}
    QPushButton#record {{ background: {record}; color: {on_record}; font-weight: 700; font-size: 16px; min-height: 40px; }}
    QPushButton#record:hover {{ background: {accent}; }}
    QPushButton#record[active="true"] {{ background: #a74132; color: white; }}
    QComboBox {{ padding-right: 23px; }}
    QComboBox::drop-down {{ border: none; width: 22px; }}
    QComboBox::down-arrow {{ image: none; }}
    QComboBox QAbstractItemView {{ background: {field}; padding: 4px; }}
    QSlider::groove:horizontal {{ height: 5px; background: {line}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ width: 14px; margin: -5px 0; background: {accent}; border-radius: 7px; }}
    QCheckBox {{ font-weight: 600; padding: 5px 0; }}
    QCheckBox::indicator {{ width: 16px; height: 16px; background: {field}; border: 1px solid {muted}; border-radius: 5px; }}
    QCheckBox::indicator:checked {{ background: {accent}; border: 2px solid {line}; }}
    QScrollBar:vertical {{ background: {card}; width: 9px; }}
    QScrollBar::handle:vertical {{ background: {line}; min-height: 30px; border-radius: 4px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    """


def caption(widget, dark):
    if __import__('sys').platform == 'win32':
        import ctypes
        from ctypes import wintypes
        try:
            set_attr = ctypes.windll.dwmapi.DwmSetWindowAttribute
            hwnd = wintypes.HWND(int(widget.winId()))
            for attribute, value in [(20, int(dark)), (35, 0x1f2122 if dark else 0xe4eef4)]:
                number = wintypes.DWORD(value)
                set_attr(hwnd, attribute, ctypes.byref(number), ctypes.sizeof(number))
        except (OSError, AttributeError):
            pass  # Keep native decorations on older Windows.

