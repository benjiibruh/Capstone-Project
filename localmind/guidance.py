"""I keep file paths readable and ask for approval before changes."""
from pathlib import Path
from html import escape
from PySide6.QtCore import Qt
from PySide6.QtCore import QSize
from PySide6.QtGui import QTextDocument, QTextOption, QPalette, QAbstractTextDocumentLayout
from PySide6.QtWidgets import (
    QToolButton,
    QMessageBox,
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QComboBox,
    QDialogButtonBox,
    QFileDialog,
    QTextEdit,
    QCheckBox,
    QFormLayout,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QStyle,
)


class WrappedPathDelegate(QStyledItemDelegate):

    def document(self, option, index):
        doc = QTextDocument()
        doc.setDefaultFont(option.font)
        doc.setDocumentMargin(7)
        text_option = QTextOption()
        text_option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        doc.setDefaultTextOption(text_option)
        doc.setPlainText(str(index.data() or ""))
        doc.setTextWidth(max(30, option.rect.width()))
        return doc

    def paint(self, painter, option, index):
        styled = QStyleOptionViewItem(option)
        self.initStyleOption(styled, index)
        doc = self.document(styled, index)
        styled.text = ""
        style = styled.widget.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, styled, painter, styled.widget)
        painter.save()
        painter.setClipRect(styled.rect)
        painter.translate(styled.rect.topLeft())
        context = QAbstractTextDocumentLayout.PaintContext()
        color = (QPalette.ColorRole.HighlightedText
                 if styled.state & QStyle.StateFlag.State_Selected else QPalette.ColorRole.Text)
        context.palette.setColor(QPalette.ColorRole.Text, styled.palette.color(color))
        doc.documentLayout().draw(painter, context)
        painter.restore()

    def sizeHint(self, option, index):
        styled = QStyleOptionViewItem(option)
        self.initStyleOption(styled, index)
        styled.rect.setWidth(self.parent().columnWidth(index.column()) - 1)
        doc = self.document(styled, index)
        return QSize(int(doc.textWidth()), max(42, int(doc.size().height()) + 2))


class InfoButton(QToolButton):

    def __init__(self, title, description, parent=None):
        super().__init__(parent)
        self.setText("i")
        self.setObjectName("infoButton")
        self.setFixedSize(26, 26)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f"About {title}")
        self.setAccessibleDescription(description)
        self.setToolTip("<qt>" + escape(description) + "</qt>")
        self.setToolTipDuration(30000)
        self.clicked.connect(lambda: QMessageBox.information(self, title, description))


def explain(layout, control, title, description):
    control.setToolTip("<qt>" + escape(description) + "</qt>")
    control.setAccessibleDescription(description)
    info = InfoButton(title, description)
    layout.insertWidget(layout.indexOf(control) + 1, info)
    return info


class EditDialog(QDialog):

    def __init__(self, item, categories, root, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Change this suggestion")
        self.resize(780, 520)
        layout = QVBoxLayout(self)
        note = QLabel(
            "Only the suggestion changes here. Your file stays where it is until you approve it."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        source = QTextEdit()
        source.setPlainText(item.source)
        source.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
        source.setReadOnly(True)
        source.setFixedHeight(76)
        source.setAccessibleName("Complete current file path")
        form.addRow("Current file:", source)
        self.category = QComboBox()
        self.category.addItems(categories)
        self.category.setCurrentText(item.category)
        form.addRow("Category:", self.category)
        self.folder = QLineEdit(str(Path(item.destination).parent))
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder)
        browse = QToolButton()
        browse.setText("Choose folder…")
        browse.clicked.connect(self.browse)
        folder_row.addWidget(browse)
        explain(
            folder_row,
            browse,
            "New location",
            f"Choose a folder inside {root}. You can also type a new folder location; LocalMind creates it only when you approve the move.",
        )
        form.addRow("Move into:", folder_row)
        self.filename = QLineEdit(Path(item.destination).name)
        self.filename.setAccessibleName("Proposed filename")
        form.addRow("Filename:", self.filename)
        self.path_preview = QTextEdit()
        self.path_preview.setReadOnly(True)
        self.path_preview.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
        self.path_preview.setFixedHeight(76)
        self.path_preview.setAccessibleName("Complete proposed file path")
        form.addRow("Full new path:", self.path_preview)
        self.folder.textChanged.connect(self.update_preview)
        self.filename.textChanged.connect(self.update_preview)
        self.update_preview()
        layout.addLayout(form)
        note = QLabel(
            f"Keep the file extension ({Path(item.source).suffix}). Leaving the folder unchanged and changing the name creates a rename-only action."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.folder.setAccessibleName("Proposed destination folder")

    def browse(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Choose the new folder", self.folder.text()
        )
        if folder:
            self.folder.setText(folder)

    def destination(self):
        return str(Path(self.folder.text()) / self.filename.text())

    def update_preview(self):
        self.path_preview.setPlainText(self.destination())


class ConfirmDialog(QDialog):

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Review and approve file changes")
        self.resize(780, 510)
        layout = QVBoxLayout(self)
        label = QLabel(
            f"You are about to change {len(items)} file(s). Check each current and new location below."
        )
        label.setWordWrap(True)
        layout.addWidget(label)
        paths = QTextEdit()
        paths.setReadOnly(True)
        paths.setAccessibleName("Complete file changes awaiting approval")
        paths.setPlainText(
            "\n\n".join(
                f"FILE {number}\nCurrent: {item.source}\nNew:     {item.destination}"
                for number, item in enumerate(items, 1)
            )
        )
        layout.addWidget(paths)
        self.acknowledge = QCheckBox("I have reviewed these file names and locations.")
        layout.addWidget(self.acknowledge)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.apply = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply.setText("Approve and apply changes")
        self.apply.setEnabled(False)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(
            "Back to suggestions"
        )
        self.acknowledge.toggled.connect(self.apply.setEnabled)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


STYLE = """
QWidget { color: #f0f0f0; font-size: 10pt; background-color: #202020; }
QWidget#sidebar { background: #191919; border-right: 1px solid #383838; }
QToolButton#navigation { background: transparent; border: 1px solid transparent; padding: 7px; text-align: left; }
QToolButton#navigation:hover { background: #303030; }
QToolButton#navigation:checked { background: #343434; border-left: 3px solid #70c7ff; }
QToolButton#navigation:disabled { color: #999999; }
QLabel { background: transparent; }
QLabel#pageTitle { font-size: 19pt; font-weight: 600; }
QLabel#sectionTitle { font-size: 12pt; font-weight: 600; }
QLabel#nextStep { background: #25323a; border-left: 3px solid #70c7ff; padding: 9px; }
QLabel#emptyState { background: #252525; border: 1px solid #414141; padding: 14px; }
QPushButton, QToolButton { background: #323232; border: 1px solid #505050; border-radius: 4px; padding: 6px 10px; }
QPushButton:hover, QToolButton:hover { background: #404040; }
QPushButton:disabled, QToolButton:disabled { color: #969696; background: #292929; border-color: #393939; }
QPushButton#primaryButton { background: #76caff; color: #102331; font-weight: 600; }
QPushButton#primaryButton:hover { background: #a0daff; }
QPushButton#primaryButton:disabled { background: #343a3e; color: #aaaaaa; }
QToolButton#infoButton { padding: 0; border: 1px solid #717171; border-radius: 13px; color: #a6ddff; }
QToolTip { background: #323232; color: #ffffff; border: 1px solid #626262; padding: 6px; }
QLineEdit, QComboBox, QTextEdit { background: #292929; border: 1px solid #515151; border-radius: 4px; padding: 6px; }
QAbstractItemView, QLineEdit, QTextEdit { selection-background-color: #35536a; selection-color: white; }
QTableWidget { background: #202020; alternate-background-color: #252525; border: 1px solid #424242; gridline-color: #343434; }
QHeaderView::section, QTableCornerButton::section { background: #2b2b2b; color: #eeeeee; padding: 8px; border: 0; border-right: 1px solid #484848; }
QTabWidget::pane { border: none; padding: 7px; }
QCheckBox { spacing: 8px; }
QPushButton:focus, QToolButton:focus, QToolButton#navigation:focus, QToolButton#infoButton:focus,
QLineEdit:focus, QComboBox:focus, QTextEdit:focus, QTableWidget:focus { border: 2px solid #90d4ff; }
"""
