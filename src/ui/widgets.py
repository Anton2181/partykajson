"""Reusable tree sorting items and SVG viewer."""

from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QPainter
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QTreeWidgetItem, QWidget


class NumericSortItem(QTreeWidgetItem):
    def __lt__(self, other):
        column = self.treeWidget().sortColumn()
        key1 = self.text(column)
        key2 = other.text(column)

        # Attempt numeric conversion for sorting
        try:
            return float(key1) < float(key2)
        except ValueError:
            return key1 < key2



class AssignmentSortItem(QTreeWidgetItem):
    def __lt__(self, other):
        column = self.treeWidget().sortColumn()

        # Level 0: People (Top-level items have no parent)
        if self.parent() is None and other.parent() is None:
            if column == 2:
                # Sort by number of tasks if user clicks the "Detail" column header
                try:
                    n1 = int(self.text(2).split()[0])
                    n2 = int(other.text(2).split()[0])
                    return n1 < n2
                except (ValueError, IndexError):
                    pass
            # Default: sort people alphabetically by name (Col 0)
            return self.text(0).lower() < other.text(0).lower()

        # Level 1: Tasks (Items under a person)
        if self.parent() is not None and other.parent() is not None:
            # If sorting by Person/Task (Col 0) or Detail (Col 2),
            # use the chronological sort key (week, day_num).
            if column == 0 or column == 2:
                v1 = self.data(2, Qt.ItemDataRole.UserRole)
                v2 = other.data(2, Qt.ItemDataRole.UserRole)
                if v1 is not None and v2 is not None:
                    return v1 < v2

            # Default to string sort for other columns (e.g., Method)
            return self.text(column).lower() < other.text(column).lower()

        return super().__lt__(other)



class SvgViewer(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.renderer = QSvgRenderer()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Scale aspect ratio correctly (contain)
        if not self.renderer.isValid():
            return

        s = self.size()
        w, h = s.width(), s.height()

        view_box = self.renderer.viewBox()
        vb_w = view_box.width()
        vb_h = view_box.height()

        if vb_w == 0 or vb_h == 0:
            return

        # Aspect Ratio logic
        scale = min(w / vb_w, h / vb_h)
        target_w = vb_w * scale
        target_h = vb_h * scale

        x = (w - target_w) // 2
        y = (h - target_h) // 2

        target_rect = QRectF(float(x), float(y), float(target_w), float(target_h))
        self.renderer.render(painter, target_rect)
        painter.end()

    def load(self, filename):
        self.renderer.load(filename)
        self.update()

