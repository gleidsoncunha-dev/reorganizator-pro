"""Diálogos da interface. A janela recebe uma instância e os testes a substituem."""

from html import escape
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)


class Dialogs:
    def __init__(self, parent=None):
        self.parent = parent

    def error(self, title, message):
        QMessageBox.warning(self.parent, title, message)

    def info(self, title, message):
        QMessageBox.information(self.parent, title, message)

    def confirm(self, title, message, accept="Confirmar"):
        box = QMessageBox(QMessageBox.Question, title, message, parent=self.parent)
        accept_button = box.addButton(accept, QMessageBox.AcceptRole)
        cancel = box.addButton("Cancelar", QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is accept_button

    def open_file(self, title, pattern):
        path, _ = QFileDialog.getOpenFileName(self.parent, title, "", pattern)
        return Path(path) if path else None

    def open_directory(self, title):
        path = QFileDialog.getExistingDirectory(self.parent, title)
        return Path(path) if path else None

    def save_file(self, title, pattern, suggestion=""):
        path, _ = QFileDialog.getSaveFileName(
            self.parent,
            title,
            suggestion,
            pattern,
            options=QFileDialog.DontConfirmOverwrite,
        )
        return Path(path) if path else None

    def text(self, title, prompt, default=""):
        value, accepted = QInputDialog.getText(
            self.parent, title, prompt, QLineEdit.Normal, default
        )
        return value if accepted else None

    def note(self, title, prompt):
        value, accepted = QInputDialog.getMultiLineText(self.parent, title, prompt, "")
        return value if accepted else None

    def choose(self, title, prompt, choices, accept="OK"):
        """Escolha entre pares (rótulo, valor). ``None`` quando cancelado."""
        dialog = QInputDialog(self.parent)
        dialog.setWindowTitle(title)
        dialog.setLabelText(prompt)
        dialog.setComboBoxItems([label for label, _ in choices])
        dialog.setOkButtonText(accept)
        dialog.setCancelButtonText("Cancelar")
        if dialog.exec() == QDialog.Accepted:
            return dict(choices)[dialog.textValue()]
        return None

    def choose_comparison_base(self, choices):
        dialog = QInputDialog(self.parent)
        dialog.setWindowTitle("Comparar varreduras")
        dialog.setLabelText(
            "Escolha a varredura anterior para comparar com a selecionada."
        )
        dialog.setComboBoxItems([label for label, _ in choices])
        dialog.setOkButtonText("Comparar")
        dialog.setCancelButtonText("Cancelar")
        if dialog.exec() == QDialog.Accepted:
            return dict(choices)[dialog.textValue()]
        return None

    def correction(self, categories, category, target):
        dialog = CorrectionDialog(categories, category, target, self.parent)
        return dialog.values() if dialog.exec() == QDialog.Accepted else None

    def simulation_options(self):
        dialog = SimulationDialog(self.parent)
        return dialog.options() if dialog.exec() == QDialog.Accepted else None

    def hash_limits(self):
        dialog = HashDialog(self.parent)
        return dialog.limits() if dialog.exec() == QDialog.Accepted else None

    def export_options(self):
        dialog = ExportDialog(self.parent)
        return dialog.options() if dialog.exec() == QDialog.Accepted else None

    def recovery(self, root):
        dialog = RecoveryDialog(root, self.parent)
        return dialog.values() if dialog.exec() == QDialog.Accepted else None

    def synchronization(self, path):
        """Pergunta se a pasta é sincronizada. ``None`` quando cancelado."""
        box = QMessageBox(
            QMessageBox.Question,
            "Declarar sincronização",
            f"{path}\n\nHá pastas temporárias do Google Drive acima desta pasta, mas "
            "a configuração do cliente não a identifica. Ela é sincronizada pelo "
            "Google Drive?",
            parent=self.parent,
        )
        synced = box.addButton("É &sincronizada", QMessageBox.YesRole)
        local = box.addButton("&Não é sincronizada", QMessageBox.NoRole)
        cancel = box.addButton("Cancelar", QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return {synced: True, local: False}.get(box.clickedButton())


def _buttons(dialog, accept):
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText(accept)
    buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    return buttons


class SimulationDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Simular plano")
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "A simulação lista operações hipotéticas. Nenhum arquivo ou "
                "diretório é criado, movido ou alterado."
            )
        )
        states = QGroupBox("Estados de proposta")
        states_layout = QHBoxLayout(states)
        self.states = {}
        for key, name, checked in (
            ("alta", "&Alta", True),
            ("conferencia", "&Conferência", True),
            ("manual", "&Manual", False),
        ):
            box = QCheckBox(name)
            box.setChecked(checked)
            self.states[key] = box
            states_layout.addWidget(box)
        layout.addWidget(states)
        kinds = QGroupBox("Tipos de item")
        kinds_layout = QHBoxLayout(kinds)
        self.kinds = {}
        for key, name, checked in (
            ("arquivo", "A&rquivos", True),
            ("diretorio", "&Pastas", False),
        ):
            box = QCheckBox(name)
            box.setChecked(checked)
            self.kinds[key] = box
            kinds_layout.addWidget(box)
        layout.addWidget(kinds)
        destination = QHBoxLayout()
        self.destination = QLineEdit()
        self.destination.setPlaceholderText("Padrão: a própria raiz da origem")
        self.destination.setAccessibleName("Raiz de destino")
        choose = QPushButton("Escolher &destino…")
        choose.clicked.connect(self._choose)
        destination.addWidget(self.destination, 1)
        destination.addWidget(choose)
        layout.addWidget(QLabel("Raiz de destino"))
        layout.addLayout(destination)
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        layout.addWidget(self.warning)
        layout.addWidget(_buttons(self, "Simular"))

    def _choose(self):
        path = QFileDialog.getExistingDirectory(self, "Raiz de destino")
        if path:
            self.destination.setText(path)

    def accept(self):
        if not any(box.isChecked() for box in self.states.values()):
            self.warning.setText("Escolha ao menos um estado de proposta.")
            return
        if not any(box.isChecked() for box in self.kinds.values()):
            self.warning.setText("Escolha ao menos um tipo de item.")
            return
        super().accept()

    def options(self):
        destination = self.destination.text().strip()
        return {
            "states": tuple(key for key, box in self.states.items() if box.isChecked()),
            "kinds": tuple(key for key, box in self.kinds.items() if box.isChecked()),
            "destination": Path(destination) if destination else None,
        }


class HashDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Calcular hash")
        layout = QVBoxLayout(self)
        note = QLabel(
            "O hash lê o conteúdo de arquivos regulares, locais e com o mesmo "
            "tamanho, dentro do orçamento abaixo. Arquivos somente na nuvem, "
            "nativos, atalhos e excluídos ficam fora."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        self.megabytes = QSpinBox()
        self.megabytes.setRange(1, 4096)
        self.megabytes.setValue(64)
        self.megabytes.setSuffix(" MiB")
        self.files = QSpinBox()
        self.files.setRange(1, 1000)
        self.files.setValue(100)
        form.addRow("Limite de &leitura", self.megabytes)
        form.addRow("Limite de &arquivos", self.files)
        layout.addLayout(form)
        layout.addWidget(_buttons(self, "Calcular"))

    def limits(self):
        return self.megabytes.value() * 1024 * 1024, self.files.value()


class ExportDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Exportar plano")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.kind = QComboBox()
        for key, name in (("xlsx", "XLSX"), ("csv", "CSV"), ("json", "JSON")):
            self.kind.addItem(name, key)
        form.addRow("&Formato", self.kind)
        layout.addLayout(form)
        output = QHBoxLayout()
        self.output = QLineEdit()
        self.output.setPlaceholderText("Padrão: pasta exportacoes do catálogo")
        self.output.setAccessibleName("Arquivo de saída")
        choose = QPushButton("&Salvar como…")
        choose.clicked.connect(self._choose)
        output.addWidget(self.output, 1)
        output.addWidget(choose)
        layout.addLayout(output)
        note = QLabel(
            "A saída precisa ficar em pasta local com permissões privadas, fora de "
            "repositórios Git e das raízes do plano. Arquivos existentes não são "
            "substituídos."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addWidget(_buttons(self, "Exportar"))

    def _choose(self):
        kind = self.kind.currentData()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar exportação",
            "",
            f"{kind.upper()} (*.{kind})",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if path:
            self.output.setText(path)

    def options(self):
        output = self.output.text().strip()
        return self.kind.currentData(), Path(output) if output else None


class RecoveryDialog(QDialog):
    """Autorização de execução na raiz, com a forma de recuperação (SPEC §8.2)."""

    def __init__(self, root, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Autorizar execução na raiz")
        layout = QVBoxLayout(self)
        note = QLabel(
            f"<b>{escape(root['caminho'])}</b><br>"
            "Com a autorização, planos aprovados poderão criar pastas, mover, "
            "renomear e enviar itens à Lixeira dentro desta raiz. Nada é apagado em "
            "definitivo. A autorização vale enquanto o perfil, a conta do Drive e a "
            "pasta continuarem os mesmos."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        self.method = QComboBox()
        self.method.addItem("Backup independente", "backup_independente")
        if root["perfil"] == "drive_espelho":
            self.method.addItem("Lixeira do Google Drive", "lixeira_drive")
        self.method.addItem("Outra forma (descreva)", "outro")
        form.addRow("Como recuperar os &arquivos", self.method)
        self.note = QLineEdit()
        self.note.setAccessibleName("Descrição da forma de recuperação")
        self.note.setMinimumWidth(420)
        form.addRow("&Descrição", self.note)
        layout.addLayout(form)
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        layout.addWidget(self.warning)
        layout.addWidget(_buttons(self, "Autorizar"))

    def accept(self):
        if self.method.currentData() == "outro" and not self.note.text().strip():
            self.warning.setText("Descreva a forma de recuperação.")
            self.note.setFocus()
            return
        super().accept()

    def values(self):
        return self.method.currentData(), self.note.text().strip() or None


class CorrectionDialog(QDialog):
    """Corrige categoria e destino de uma proposta. O destino não é recalculado."""

    def __init__(self, categories, category, target, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Corrigir proposta")
        layout = QVBoxLayout(self)
        note = QLabel(
            "A correção fica registrada no catálogo, com operador e horário. A proposta "
            "das regras continua disponível. Trocar a categoria não refaz o destino: "
            "revise o caminho abaixo."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        self.category = QComboBox()
        if category is None:
            self.category.addItem("(sem categoria)", None)
        for item in categories:
            self.category.addItem(f"{item['id']} · {item['departamento']}", item["id"])
        position = self.category.findData(category) if category else 0
        self.category.setCurrentIndex(max(position, 0))
        form.addRow("&Categoria", self.category)
        self.target = QLineEdit(target or "")
        self.target.setAccessibleName("Destino relativo à raiz de destino")
        self.target.setMinimumWidth(520)
        form.addRow("&Destino", self.target)
        layout.addLayout(form)
        layout.addWidget(_buttons(self, "Registrar correção"))

    def values(self):
        target = self.target.text().strip()
        return self.category.currentData(), target or None
