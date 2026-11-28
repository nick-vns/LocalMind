import sys
from dataclasses import replace

from PySide6.QtCore import qVersion
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from localmind import __version__

from .theme import UI


SHORTCUTS = (
    ("New conversation", "Ctrl+N"),
    ("Search conversations", "Ctrl+K"),
    ("Open settings", "Ctrl+,"),
    ("Focus message input", "Ctrl+L"),
)


def native_shortcut(key):
    return QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)


class SettingsDialog(QDialog):
    def __init__(self, config, parent, models=()):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.resize(650, 458)
        self.config = config
        layout = QVBoxLayout(self)
        layout.setContentsMargins(UI.lg, UI.lg, UI.lg, UI.lg)
        layout.setSpacing(UI.md)
        version = QLabel(f"LocalMind v{__version__}")
        version.setObjectName("dialogHeading")
        layout.addWidget(version)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)

        general = self.page("General")
        self.theme = QComboBox()
        self.theme.addItems(["Dark", "Light"])
        self.theme.setCurrentText(config.theme.title())
        general.addRow("Appearance", self.theme)
        self.startup = QCheckBox("Open the most recent conversation after unlock")
        self.startup.setChecked(config.reopen_last_chat)
        general.addRow("After unlock", self.startup)
        self.prompt = QPlainTextEdit(config.system_prompt)
        self.prompt.setFixedHeight(76)
        general.addRow("Personal instructions", self.prompt)
        shortcut_lines = [f"{label}   {native_shortcut(key)}" for label, key in SHORTCUTS]
        shortcut_lines.append("Dismiss dialog or stop a reply   Esc")
        general.addRow("Keyboard shortcuts", QLabel("\n".join(shortcut_lines)))

        ai = self.page("AI Models")
        self.default_model = QComboBox()
        self.default_model.addItem("Automatic preference", "")
        for model in models:
            self.default_model.addItem(model, model)
        if config.model and self.default_model.findData(config.model) < 0:
            self.default_model.addItem(f"{config.model} (unavailable)", config.model)
        self.default_model.setCurrentIndex(self.default_model.findData(config.model))
        ai.addRow("Default model", self.default_model)
        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0, 2)
        self.temperature.setSingleStep(0.1)
        self.temperature.setValue(config.temperature)
        ai.addRow("Temperature", self.temperature)
        self.low_memory = QCheckBox("Use 2,048 context tokens and unload after each reply")
        self.low_memory.setChecked(config.low_memory)
        ai.addRow("Low Memory Mode", self.low_memory)
        self.tokens = self.spin(ai, "Context tokens", 512, 131072, config.context_tokens)
        self.keep_alive = self.spin(ai, "Model keep-alive (seconds)", 0, 3600, config.keep_alive_seconds)
        self.keep_alive.setSpecialValueText("0 (unload immediately)")
        for override in (self.tokens, self.keep_alive):
            override.setEnabled(not config.low_memory)
            self.low_memory.toggled.connect(override.setDisabled)
        self.count = self.spin(ai, "Maximum history messages", 1, 100, config.context_messages)
        self.characters = self.spin(ai, "Maximum prompt characters", 500, 24000, config.context_chars)

        privacy = self.page("Privacy & Security")
        privacy.addRow("Vault", QLabel("Encrypted with AES-256-GCM"))
        privacy.addRow("Passphrase protection", QLabel("Argon2id"))
        privacy.addRow("Inference policy", QLabel("Local Ollama only · cloud must be disabled"))
        endpoint = QLineEdit(config.endpoint)
        endpoint.setReadOnly(True)
        privacy.addRow("Ollama address", endpoint)
        self.lock_minutes = self.spin(privacy, "Lock after inactivity (minutes)", 1, 120, config.lock_minutes)
        self.change_passphrase = QPushButton("Change passphrase…")
        self.lock_now = QPushButton("Lock now")
        privacy.addRow(self.change_passphrase, self.lock_now)

        memory = self.page("Memory")
        self.memory = QCheckBox("Include enabled entries in new replies")
        self.memory.setChecked(config.memory_enabled)
        memory.addRow("Personal memory", self.memory)
        self.manage_memory = QPushButton("Manage memories…")
        memory.addRow(self.manage_memory)

        about = self.page("About")
        intro = QLabel("LocalMind is a personal AI workspace for macOS. It uses an installed Ollama model "
                       "and keeps your conversations and memories in a passphrase-protected vault.")
        intro.setWordWrap(True)
        about.addRow(intro)
        about.addRow("Version", QLabel(__version__))
        about.addRow("Python", QLabel(sys.version.split()[0]))
        about.addRow("Qt", QLabel(qVersion()))

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setProperty("primary", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def page(self, title):
        page = QWidget()
        page.setObjectName("settingsPage")
        form = QFormLayout(page)
        form.setContentsMargins(UI.lg, UI.lg, UI.lg, UI.lg)
        form.setVerticalSpacing(UI.sm)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.tabs.addTab(page, title)
        return form

    @staticmethod
    def spin(form, label, minimum, maximum, value):
        box = QSpinBox()
        box.setRange(minimum, maximum)
        box.setValue(value)
        form.addRow(label, box)
        return box

    def accept(self):
        try:
            self.config = replace(
                self.config, system_prompt=self.prompt.toPlainText(), model=self.default_model.currentData(),
                temperature=self.temperature.value(), theme=self.theme.currentText().lower(),
                context_messages=self.count.value(), context_chars=self.characters.value(),
                lock_minutes=self.lock_minutes.value(), memory_enabled=self.memory.isChecked(),
                low_memory=self.low_memory.isChecked(), context_tokens=self.tokens.value(),
                keep_alive_seconds=self.keep_alive.value(), reopen_last_chat=self.startup.isChecked(),
            )
        except ValueError as error:
            QMessageBox.warning(self, "Invalid settings", str(error))
            return
        super().accept()
