"""深色主题 QSS。"""

DARK_QSS = """
* {
    font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
    font-size: 14px;
}
QMainWindow, QDialog {
    background-color: #1e1f22;
    color: #e6e6e6;
}
QLabel {
    color: #e6e6e6;
}
QGroupBox {
    border: 1px solid #3a3d42;
    border-radius: 6px;
    margin-top: 12px;
    padding-top: 8px;
    color: #cfd3d8;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: #9aa0a8;
}
QPushButton {
    background-color: #2b2d31;
    border: 1px solid #3f4348;
    border-radius: 5px;
    padding: 6px 16px;
    color: #e6e6e6;
}
QPushButton:hover { background-color: #35383d; }
QPushButton:pressed { background-color: #232529; }
QPushButton:disabled { color: #6a6f76; background-color: #26282c; }
QPushButton#primary {
    background-color: #2f6fed;
    border-color: #2f6fed;
    color: #ffffff;
}
QPushButton#primary:hover { background-color: #3d7bf0; }
QPushButton#danger {
    background-color: #b33a3a;
    border-color: #b33a3a;
    color: #ffffff;
}
QPushButton#danger:hover { background-color: #c24444; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit {
    background-color: #26282c;
    border: 1px solid #3f4348;
    border-radius: 4px;
    padding: 4px 6px;
    color: #e6e6e6;
    selection-background-color: #2f6fed;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border-color: #2f6fed;
}
QComboBox::drop-down { border: none; }
QComboBox QAbstractItemView {
    background-color: #26282c;
    color: #e6e6e6;
    selection-background-color: #2f6fed;
}
QTableWidget {
    background-color: #232529;
    alternate-background-color: #282a2f;
    color: #e6e6e6;
    gridline-color: #3a3d42;
    border: 1px solid #3a3d42;
    border-radius: 4px;
}
QHeaderView::section {
    background-color: #2b2d31;
    color: #cfd3d8;
    border: none;
    border-right: 1px solid #3a3d42;
    border-bottom: 1px solid #3a3d42;
    padding: 5px;
}
QStatusBar {
    background-color: #1a1b1e;
    color: #9aa0a8;
}
QTabWidget::pane { border: 1px solid #3a3d42; }
QTabBar::tab {
    background-color: #26282c;
    padding: 6px 14px;
    border: 1px solid #3a3d42;
    color: #9aa0a8;
}
QTabBar::tab:selected {
    background-color: #2f6fed;
    color: #ffffff;
}
QCheckBox { color: #e6e6e6; spacing: 6px; }
QCheckBox::indicator {
    width: 15px; height: 15px;
    border: 1px solid #3f4348;
    border-radius: 3px;
    background-color: #26282c;
}
QCheckBox::indicator:checked { background-color: #2f6fed; border-color: #2f6fed; }
QScrollBar:vertical { background: #1a1b1e; width: 10px; }
QScrollBar::handle:vertical { background: #3f4348; border-radius: 5px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""
