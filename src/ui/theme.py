"""Shared colors and Qt stylesheet."""

COLORS = {
    "bg": "#FDFCF8",
    "surface": "#FFFFFF",
    "surface_hover": "#FAFAFA",
    "text_primary": "#2D2A26",
    "text_secondary": "#6B665E",
    "border": "#EBE8E0",
    "accent_primary": "#E2B49A",
    "accent_secondary": "#A8C6A3",
    "accent_gold": "#DBCB96",
    "danger": "#E29A9A",
    "success": "#A8C6A3",
    "selection_bg": "#EBF8FF",
    "selection_text": "#1565c0",
    "blue": "#4A90E2",
    "console_bg": "#FAFAFA",
    "chart_bg": "#FDFCF8",
    "axis_text": "#6B665E",
    "axis_line": "#EBE8E0",
    "graph_obj": "#FF9F43", # Nice Orange
    "graph_pen": "#EE5253"  # Stronger Red
}

LIGHT_THEME = f"""
QMainWindow {{
    background-color: {COLORS["bg"]};
    color: {COLORS["text_primary"]};
}}
QWidget {{
    background-color: {COLORS["bg"]};
    color: {COLORS["text_primary"]};
    font-family: '.AppleSystemUIFont';
    font-size: 14px;
}}
QGroupBox {{
    border: 1px solid {COLORS["border"]};
    border-radius: 12px;
    margin-top: 10px;
    font-weight: bold;
    background-color: {COLORS["surface"]};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
    color: {COLORS["text_secondary"]};
}}
QPushButton {{
    background-color: {COLORS["accent_primary"]};
    color: {COLORS["text_primary"]};
    border: none;
    border-radius: 8px;
    padding: 8px 16px;
    font-weight: bold;
}}
QPushButton:hover {{
    background-color: {COLORS["accent_gold"]};
}}
QPushButton:pressed {{
    background-color: {COLORS["accent_secondary"]};
}}
QPushButton:disabled {{
    background-color: {COLORS["border"]};
    color: {COLORS["text_secondary"]};
}}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QListWidget, QTextEdit, QTreeWidget {{
    background-color: {COLORS["surface"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 8px;
    padding: 4px;
    color: {COLORS["text_primary"]};
    selection-background-color: {COLORS["selection_bg"]};
    selection-color: {COLORS["selection_text"]};
}}
QListWidget::item {{
    padding: 4px;
    border-bottom: 1px solid {COLORS["border"]};
}}
QListWidget::item:selected {{
    background-color: {COLORS["selection_bg"]};
    color: {COLORS["selection_text"]};
}}
QScrollBar:vertical {{
    background-color: {COLORS["bg"]};
    width: 12px;
    margin: 0px;
}}
QScrollBar::handle:vertical {{
    background-color: {COLORS["border"]};
    min-height: 20px;
    border-radius: 6px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
    background: none;
}}
QScrollBar:horizontal {{
    background-color: {COLORS["bg"]};
    height: 12px;
    margin: 0px;
}}
QScrollBar::handle:horizontal {{
    background-color: {COLORS["border"]};
    min-width: 20px;
    border-radius: 6px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
    background: none;
}}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: none;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
}}
QAbstractScrollArea::corner {{
    background: {COLORS["bg"]};
    border: none;
}}
QMenu {{
    background-color: {COLORS["surface"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 8px;
    padding: 5px;
}}
QMenu::item {{
    padding: 8px 16px;
    border-radius: 4px;
}}
QMenu::item:selected {{
    background-color: {COLORS["selection_bg"]};
    color: {COLORS["selection_text"]};
}}
QTabWidget::pane {{
    border: 1px solid {COLORS["border"]};
    background-color: {COLORS["surface"]};
}}
QTabBar::tab {{
    background: {COLORS["surface"]};
    border: 1px solid {COLORS["border"]};
    border-bottom: none;
    padding: 8px 16px;
    color: {COLORS["text_secondary"]};
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    margin-right: 2px;
}}
QTabBar::tab:selected {{
    background: {COLORS["bg"]};
    color: {COLORS["text_primary"]};
    font-weight: bold;
    border-bottom: 2px solid {COLORS["accent_primary"]};
}}
QHeaderView::section {{
    background-color: {COLORS["surface_hover"]};
    padding: 6px;
    border: 1px solid {COLORS["border"]};
    color: {COLORS["text_secondary"]};
    font-weight: bold;
}}
QTreeWidget {{
    background-color: {COLORS["surface"]};
    alternate-background-color: {COLORS["surface_hover"]};
}}
QRadioButton {{
    color: {COLORS["text_primary"]};
    spacing: 8px;
    padding: 2px;
}}
QRadioButton::indicator {{
    width: 14px;
    height: 14px;
    border: 1px solid {COLORS["border"]};
    border-radius: 8px;
    background-color: {COLORS["surface"]};
}}
QRadioButton::indicator:checked {{
    background-color: {COLORS["accent_primary"]};
    border: 1px solid {COLORS["accent_primary"]};
}}
QRadioButton::indicator:unchecked:hover {{
    border: 1px solid {COLORS["accent_gold"]};
}}
"""
