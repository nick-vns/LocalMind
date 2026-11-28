from dataclasses import replace

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
)


class SettingsDialog(QDialog):
    def __init__(self, config, parent):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.resize(520, 400)
        self.config = config
        form = QFormLayout(self)
        self.prompt = QPlainTextEdit(config.system_prompt)
        form.addRow("Personal instructions", self.prompt)
        self.memory = QCheckBox("Include enabled entries in new replies")
        self.memory.setChecked(config.memory_enabled)
        form.addRow("Personal memory", self.memory)
        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0, 2)
        self.temperature.setSingleStep(0.1)
        self.temperature.setValue(config.temperature)
        form.addRow("Temperature", self.temperature)
        self.theme = QComboBox()
        self.theme.addItems(["Dark", "Light"])
        self.theme.setCurrentText(config.theme.title())
        form.addRow("Appearance", self.theme)
        self.count = QSpinBox()
        self.count.setRange(1, 100)
        self.count.setValue(config.context_messages)
        form.addRow("Maximum history messages", self.count)
        self.characters = QSpinBox()
        self.characters.setRange(500, 24000)
        self.characters.setValue(config.context_chars)
        form.addRow("Maximum prompt characters", self.characters)
        self.lock_minutes = QSpinBox()
        self.lock_minutes.setRange(1, 120)
        self.lock_minutes.setValue(config.lock_minutes)
        form.addRow("Lock after inactivity (minutes)", self.lock_minutes)
        endpoint = QLineEdit(config.endpoint)
        endpoint.setReadOnly(True)
        form.addRow("Ollama address", endpoint)
        self.change_passphrase = QPushButton("Change passphrase…")
        form.addRow(self.change_passphrase)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def accept(self):
        try:
            self.config = replace(
                self.config, system_prompt=self.prompt.toPlainText(),
                temperature=self.temperature.value(), theme=self.theme.currentText().lower(),
                context_messages=self.count.value(), context_chars=self.characters.value(),
                lock_minutes=self.lock_minutes.value(), memory_enabled=self.memory.isChecked(),
            )
        except ValueError as error:
            QMessageBox.warning(self, "Invalid settings", str(error))
            return
        super().accept()
