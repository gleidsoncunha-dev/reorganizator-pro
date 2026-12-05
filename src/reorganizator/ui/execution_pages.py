"""Abas de execução do plano e de conferência de transferência (SPEC §7 e §8).

A escrita acontece só pelo executor, em raízes autorizadas, depois da prévia e
do código de confirmação. A interface mostra o que a prévia, o lote, a
reversão e a conferência devolvem, sem decidir nada por conta própria.
"""

import threading

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..transfer import RESULTS
from . import jobs, text
from .models import Column, PagedTableModel
from .pages import _button, _details, _table

OPEN_BATCH = ("em_andamento", "pausada")
DEFAULT_LIMIT = 500
MAX_LIMIT = 5000


def _named(key):
    return text.LABELS.get(key) or text.reason(key)


def _counts(counts):
    return (
        "; ".join(
            f"{_named(key)}: {text.integer(total)}"
            for key, total in counts.items()
            if total
        )
        or "nenhum"
    )


def _risks(risks):
    return "; ".join(
        f"{text.integer(total)} {text.RISKS.get(key, _named(key).lower())}"
        for key, total in risks.items()
    )


def _label(value, _row):
    return text.label(value)


def _summary_label(name):
    label = QLabel("")
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    label.setAccessibleName(name)
    return label


def _list_table(headers, name):
    """Tabela curta, carregada de uma vez (lotes do plano e conferências)."""
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setAccessibleName(name)
    table.setAlternatingRowColors(True)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setWordWrap(False)
    table.setTabKeyNavigation(False)
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    lines = table.fontMetrics().lineSpacing()
    table.setMinimumHeight(7 * lines)
    return table


def _fill(table, rows):
    table.setRowCount(len(rows))
    for position, values in enumerate(rows):
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            table.setItem(position, column, item)


def _rows(layout, *groups):
    """Uma fileira por grupo, para caber a 200% sem rolagem horizontal."""
    for group in groups:
        bar = QHBoxLayout()
        for button in group:
            bar.addWidget(button)
        bar.addStretch(1)
        layout.addLayout(bar)


def _short(execution_id):
    return execution_id[:8]


def batch_message(preview):
    """Texto da prévia do lote, com contagens, Lixeira, riscos e bloqueios."""
    operations = preview["operacoes"]
    transfers = preview["transferencias"]
    removal = preview["lixeira"]
    lines = [
        f"Plano {preview['plano_id']} · revisão {preview['revisao_plano']}",
        f"Origem: {preview['raiz_origem']['caminho']}",
        f"Destino: {preview['raiz_destino']['caminho']}",
        "",
        f"Itens no lote: {text.integer(preview['total'])}",
        *(
            f"  {_named(kind)}: {text.integer(total)}"
            for kind, total in operations.items()
            if total
        ),
        f"Bytes a mover ou transferir: {text.size(preview['bytes'])}",
    ]
    if preview["itens_nas_pastas_movidas"]:
        lines.append(
            "Itens dentro das pastas movidas: "
            f"{text.integer(preview['itens_nas_pastas_movidas'])}"
        )
    if preview["arquivos_sem_tamanho"]:
        lines.append(
            f"Arquivos sem tamanho: {text.integer(preview['arquivos_sem_tamanho'])}"
        )
    if transfers["arquivos"]:
        lines.append(
            f"Transferência entre volumes: {text.integer(transfers['arquivos'])} "
            f"arquivo(s), {text.size(transfers['bytes'])}, espaço livre no destino "
            f"{text.size(transfers['espaco_livre_no_destino'])}. A origem só vai "
            "para a Lixeira depois de a cópia conferir pelo SHA-256."
        )
    if removal["arquivos"] or removal["pastas"]:
        lines.append(
            f"Para a Lixeira: {text.integer(removal['arquivos'])} arquivo(s) e "
            f"{text.integer(removal['pastas'])} pasta(s) vazia(s), "
            f"{text.size(removal['bytes'])} · {_counts(removal['por_motivo'])}"
        )
        lines.extend(f"  {item['origem']}" for item in removal["itens"][:10])
        hidden = len(removal["itens"]) - 10 + removal["itens_omitidos"]
        if hidden > 0:
            lines.append(f"  … e mais {text.integer(hidden)}")
    if preview["riscos"]:
        lines.append(f"Riscos: {_risks(preview['riscos'])}")
    if preview["bloqueadas"]:
        lines.append(
            f"Bloqueadas (ficam fora do lote): {_counts(preview['bloqueadas'])}"
        )
    if preview["fora_do_lote"]:
        lines.append(
            f"Ficam para o próximo lote: {text.integer(preview['fora_do_lote'])}"
        )
    return "\n".join(lines)


def batch_result(status):
    items = status["itens"]
    state = status["estado"]
    if state == "pausada":
        head = "Lote pausado depois da operação em curso. Use Retomar para continuar."
    elif state == "cancelada":
        head = "Lote cancelado. O que faltava ficou sem executar."
    elif state == "concluida":
        head = "Lote concluído."
    else:
        head = f"Lote {text.label(state).lower()}."
    lines = [
        head,
        (
            f"Concluídas {text.integer(items['concluida'])} · já existiam "
            f"{text.integer(items['ja_existia'])} · bloqueadas "
            f"{text.integer(items['bloqueada'])} · falharam "
            f"{text.integer(items['falhou'])} · pendentes "
            f"{text.integer(items['pendente'])} · canceladas "
            f"{text.integer(items['cancelada'])}"
        ),
    ]
    if status["tentativas_em_aberto"]:
        lines.append(
            f"Tentativas em aberto: {text.integer(status['tentativas_em_aberto'])}. "
            "Use Recuperar antes de continuar."
        )
    if status["sincronizacao"] == "pendente":
        lines.append(
            "Sincronização com o Drive pendente: confira no site e registre o "
            "resultado."
        )
    if status["problemas"]:
        lines.append("")
        lines.append("Itens que não foram executados:")
        lines.extend(
            f"  {item['origem'] or item['destino']} · {_named(item['tipo'])} · "
            f"{_named(item['motivo']) if item['motivo'] else _named(item['estado'])}"
            for item in status["problemas"][:20]
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Execução


class ExecutionPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.main = window
        self.cancel_event = threading.Event()
        self.batches = []
        self.running = False
        self._total = 0
        self._select = None
        layout = QVBoxLayout(self)
        self.summary = _summary_label("Resumo da execução")
        self.summary.setText("Simule e aprove um plano para executar.")
        layout.addWidget(self.summary)

        # Exclusões, aprovadas separadamente das movimentações (SPEC §8.5).
        box = QGroupBox("Exclusões pela Lixeira")
        inner = QVBoxLayout(box)
        self.deletion_summary = _summary_label("Resumo das exclusões do plano")
        inner.addWidget(self.deletion_summary)
        self.suggest_button = _button("&Sugerir exclusões", self.suggest)
        self.mark_button = _button("&Marcar para exclusão…", self.mark)
        self.approve_deletions_button = _button(
            "Aprovar selecionadas…", self.approve_selected_deletions
        )
        self.approve_all_deletions_button = _button(
            "Aprovar todas…", self.approve_all_deletions
        )
        self.reject_deletions_button = _button(
            "Rejeitar selecionadas…", self.reject_selected_deletions
        )
        self.deletion_buttons = (
            self.suggest_button,
            self.mark_button,
            self.approve_deletions_button,
            self.approve_all_deletions_button,
            self.reject_deletions_button,
        )
        _rows(inner, self.deletion_buttons[:2], self.deletion_buttons[2:])
        self.deletions = PagedTableModel(
            window.catalog,
            (
                Column("exclusao", "ID", numeric=True, width=3),
                Column("caminho", "Caminho", width=22),
                Column("tipo", "Tipo", _label),
                Column("motivo", "Motivo", _label),
                Column("situacao", "Situação", _label),
                Column("decisao", "Decisão", _label),
                Column(
                    "bloqueios",
                    "Bloqueios",
                    lambda value, row: text.reasons(value),
                    width=12,
                ),
                Column(
                    "bytes",
                    "Tamanho",
                    lambda value, row: text.size(value),
                    numeric=True,
                ),
            ),
        )
        self.deletions.failed.connect(window.show_error)
        self.deletion_view = _table(self.deletions, multi=True)
        self.deletion_view.setAccessibleName("Exclusões do plano")
        self.deletion_view.setMinimumHeight(7 * self.fontMetrics().lineSpacing())
        inner.addWidget(self.deletion_view)
        layout.addWidget(box)

        # Lote: prévia com código, execução, pausa e cancelamento (SPEC §8.3).
        box = QGroupBox("Lote")
        inner = QVBoxLayout(box)
        bar = QHBoxLayout()
        self.limit = QSpinBox()
        self.limit.setRange(1, MAX_LIMIT)
        self.limit.setValue(DEFAULT_LIMIT)
        self.limit.setAccessibleName("Operações por lote")
        caption = QLabel("&Operações por lote")
        caption.setBuddy(self.limit)
        bar.addWidget(caption)
        bar.addWidget(self.limit)
        self.run_button = _button(
            "Prévia e e&xecução do lote…", self.preview, primary=True
        )
        self.pause_button = _button("Pa&usar", self.pause)
        self.stop_button = _button("&Cancelar o resto do lote", self.cancel_running)
        bar.addStretch(1)
        inner.addLayout(bar)
        _rows(inner, (self.run_button, self.pause_button, self.stop_button))
        self.progress = _summary_label("Andamento do lote")
        inner.addWidget(self.progress)
        layout.addWidget(box)

        # Lotes executados do plano.
        box = QGroupBox("Lotes executados")
        inner = QVBoxLayout(box)
        self.table = _list_table(
            (
                "Lote",
                "Estado",
                "Início",
                "Concluídas",
                "Bloqueadas",
                "Falharam",
                "Pendentes",
                "Revertidas",
                "Em aberto",
                "Sincronização",
            ),
            "Lotes executados do plano",
        )
        self.table.itemSelectionChanged.connect(self._batch_selected)
        inner.addWidget(self.table)
        self.batch_buttons = {
            "retomar": _button("&Retomar…", self.resume),
            "cancelar": _button("Ca&ncelar lote…", self.cancel_batch),
            "recuperar": _button("Recup&erar", self.recover),
            "reverter": _button("Re&verter…", self.reverse),
            "sincronizacao": _button("Re&gistrar sincronização…", self.sync),
            "conferir": _button("Con&ferir transferência", self.check),
        }
        buttons = list(self.batch_buttons.values())
        _rows(inner, buttons[:4], buttons[4:])
        self.details = _details()
        self.details.setAccessibleName("Detalhes e journal do lote selecionado")
        inner.addWidget(self.details)
        layout.addWidget(box)

    # Contexto
    def set_catalog(self, catalog):
        self.deletions.set_catalog(catalog)
        self.batches = []
        _fill(self.table, [])

    def update_actions(self, busy, context):
        if not busy:
            self.running = False
        plan = context.plan is not None
        for button in (*self.deletion_buttons, self.run_button):
            button.setEnabled(not busy and plan)
        self.limit.setEnabled(not busy)
        self.pause_button.setEnabled(self.running)
        self.stop_button.setEnabled(self.running)
        batch = self.selected_batch()
        state = batch["estado"] if batch else None
        allowed = {
            "retomar": state in OPEN_BATCH,
            "cancelar": state in OPEN_BATCH,
            "recuperar": bool(batch and batch["tentativas_em_aberto"]),
            "reverter": state in ("concluida", "cancelada", "pausada"),
            "sincronizacao": bool(batch and batch["sincronizacao"] != "nao_se_aplica"),
            "conferir": state in ("concluida", "cancelada", "pausada"),
        }
        for key, button in self.batch_buttons.items():
            button.setEnabled(not busy and allowed[key])

    def set_context(self, context):
        if context.plan is None:
            self.deletions.clear()
            self.batches = []
            _fill(self.table, [])
            self.details.clear()
            self.deletion_summary.setText("")
            self.summary.setText("Simule e aprove um plano para executar.")
            return
        self.summary.setText(
            f"Plano {context.plan}. A prévia revalida as operações aprovadas no disco "
            "e mostra o código de confirmação do lote. Origem e destino precisam "
            "estar em raízes autorizadas em Configurações. Nada é apagado em "
            "definitivo: exclusões vão para a Lixeira do Windows."
        )
        self.reload()

    def reload(self):
        plan = self.main.context.plan
        if plan is None:
            return
        from ..planning.deletions import deletion_page, deletion_summary

        self.main.catalog.read(
            deletion_summary,
            plan,
            on_result=self._deletion_summary,
            on_error=self.main.show_error,
            heavy=True,
        )
        self.deletions.set_query(deletion_page, 0, plan_id=plan)
        self.main.catalog.read(
            jobs.list_batches,
            plan,
            on_result=self._batches,
            on_error=self.main.show_error,
        )

    def _deletion_summary(self, summary):
        totals = summary["exclusoes"]
        decisions = summary["decisoes"]
        if not totals["total"]:
            self.deletion_summary.setText(
                "Nenhuma exclusão no plano. Sugira resíduos, cópias exatas e pastas "
                "que ficam vazias, ou marque itens com motivo."
            )
            return
        self.deletion_summary.setText(
            f"{text.integer(totals['total'])} exclusão(ões): "
            f"{text.integer(totals['arquivos'])} arquivo(s) e "
            f"{text.integer(totals['pastas'])} pasta(s), {text.size(totals['bytes'])} · "
            f"liberadas {text.integer(totals['liberadas'])} · bloqueadas "
            f"{text.integer(totals['bloqueadas'])} · aprovadas "
            f"{text.integer(decisions['aprovada'])} · pendentes "
            f"{text.integer(decisions['pendente'])} · rejeitadas "
            f"{text.integer(decisions['rejeitada'])}. Exclusões aprovadas entram no "
            "próximo lote, depois das movimentações."
        )

    def _batches(self, batches):
        current = self._select or (self.selected_batch() or {}).get("execucao")
        self._select = None
        self.batches = batches
        rows = []
        for batch in batches:
            items = batch["itens"]
            rows.append(
                (
                    _short(batch["execucao"]),
                    text.label(batch["estado"]),
                    text.local_time(batch["iniciada_em_utc"]),
                    text.integer(items["concluida"] + items["ja_existia"]),
                    text.integer(items["bloqueada"]),
                    text.integer(items["falhou"]),
                    text.integer(items["pendente"]),
                    text.integer(batch["revertidas"]),
                    text.integer(batch["tentativas_em_aberto"]),
                    text.label(batch["sincronizacao"]),
                )
            )
        self.table.blockSignals(True)
        _fill(self.table, rows)
        self.table.blockSignals(False)
        ids = [batch["execucao"] for batch in batches]
        if current in ids:
            self.table.selectRow(ids.index(current))
        self._batch_selected()

    def selected_batch(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows or rows[0].row() >= len(self.batches):
            return None
        return self.batches[rows[0].row()]

    def _batch_selected(self):
        self.main._update_actions()
        batch = self.selected_batch()
        if batch is None:
            self.details.clear()
            return
        self.details.setPlainText(batch_result(batch) + "\n\nCarregando o journal…")
        self.main.catalog.read(
            jobs.batch_journal,
            batch["execucao"],
            on_result=lambda journal: self._journal(batch, journal),
            on_error=self.main.show_error,
        )

    def _journal(self, batch, journal):
        if self.selected_batch() is not batch:
            return
        lines = [
            f"Lote {batch['execucao']} · operador {batch['operador']}",
            (
                f"Início {text.local_time(batch['iniciada_em_utc'])} · fim "
                f"{text.local_time(batch['encerrada_em_utc'])}"
            ),
            f"Manifesto: {batch['manifesto']}",
            batch_result(batch),
            "",
            "Journal:",
        ]
        for entry in journal["itens"]:
            lines.append(
                f"{entry['seq']} · {text.label(entry['acao'])} · "
                f"{_named(entry['tipo'])} · {text.label(entry['estado'])}"
                + (f" · {_named(entry['codigo'])}" if entry["codigo"] else "")
                + f" · {entry['origem'] or '—'} → {entry['destino']}"
            )
        if journal["proximo_cursor"] is not None:
            lines.append("… o journal completo está na CLI (execucao journal).")
        self.details.setPlainText("\n".join(lines))

    # Exclusões
    def _selected_deletions(self):
        return sorted(
            self.deletions.row(index.row())["exclusao"]
            for index in self.deletion_view.selectionModel().selectedRows()
        )

    def _deletions_done(self, message):
        self.main.status(message)
        self.main.refresh()

    def suggest(self):
        self.main.run_task(
            "Sugerindo exclusões",
            jobs.suggest_deletions,
            self.main.context.plan,
            on_result=lambda result: self._deletions_done(
                "Exclusões sugeridas: " + _counts(result["sugeridas_agora"]) + "."
            ),
        )

    def mark(self):
        path = self.main.dialogs.text(
            "Marcar para exclusão",
            "Caminho do arquivo ou pasta, relativo à raiz de origem (use / entre as "
            "pastas):",
        )
        if not path:
            return
        note = self.main.dialogs.note(
            "Motivo da exclusão", "Por que este item deve ir para a Lixeira?"
        )
        if not note or not note.strip():
            return
        self.main.run_task(
            "Marcando para exclusão",
            jobs.mark_deletions,
            self.main.context.plan,
            [path],
            note.strip(),
            on_result=lambda _: self._deletions_done(
                "Item marcado para exclusão. Ele ainda precisa de aprovação."
            ),
        )

    def approve_selected_deletions(self):
        ids = self._selected_deletions()
        if not ids:
            self.main.dialogs.info("Aprovar exclusões", "Selecione ao menos uma.")
            return
        self._deletion_preview(ids)

    def approve_all_deletions(self):
        self._deletion_preview(None)

    def _deletion_preview(self, ids):
        self.main.run_task(
            "Revalidando as exclusões",
            jobs.approve_deletions,
            self.main.context.plan,
            ids,
            on_result=lambda preview: self._confirm_deletions(ids, preview),
        )

    def _confirm_deletions(self, ids, preview):
        lines = [
            (
                f"Elegíveis: {text.integer(preview['elegiveis'])} · "
                f"{text.integer(preview['arquivos'])} arquivo(s) e "
                f"{text.integer(preview['pastas'])} pasta(s)"
            ),
            f"Para a Lixeira: {text.size(preview['bytes_para_a_lixeira'])}",
            f"Motivos: {_counts(preview['por_motivo'])}",
            f"Impedidas (bloqueadas): {text.integer(preview['impedidas'])}",
            f"Já aprovadas: {text.integer(preview['ja_aprovadas'])}",
            "",
            *(item["caminho"] for item in preview["itens"][:10]),
            *(
                [
                    f"… e mais {text.integer(len(preview['itens']) - 10 + preview['itens_omitidos'])}"
                ]
                if len(preview["itens"]) > 10 or preview["itens_omitidos"]
                else []
            ),
            "",
            (
                "A aprovação não exclui nada agora. Os itens vão para a Lixeira no "
                "próximo lote executado."
            ),
        ]
        message = "\n".join(lines)
        self.main.refresh()
        if ids is not None and preview["impedidas"]:
            self.main.dialogs.error(
                "Seleção com exclusões bloqueadas",
                f"{message}\n\nRemova as bloqueadas da seleção antes de aprovar.",
            )
            return
        if not preview["elegiveis"]:
            self.main.dialogs.info(
                "Aprovar exclusões", f"{message}\n\nNenhuma exclusão elegível."
            )
            return
        if self.main.dialogs.confirm(
            "Confirmar exclusões", message, "Aprovar exclusões"
        ):
            self.main.run_task(
                "Aprovando as exclusões",
                jobs.approve_deletions,
                self.main.context.plan,
                ids,
                preview["revisao_exclusoes"],
                on_result=lambda result: self._deletions_done(
                    f"{text.integer(result['aprovadas_agora'])} exclusão(ões) "
                    "aprovada(s)."
                ),
            )

    def reject_selected_deletions(self):
        ids = self._selected_deletions()
        if not ids:
            self.main.dialogs.info("Rejeitar exclusões", "Selecione ao menos uma.")
            return
        if not self.main.dialogs.confirm(
            "Rejeitar exclusões",
            f"Rejeitar {len(ids)} exclusão(ões)? Os itens ficam onde estão.",
            "Rejeitar",
        ):
            return
        self.main.run_task(
            "Rejeitando as exclusões",
            jobs.reject_deletions,
            self.main.context.plan,
            ids,
            on_result=lambda result: self._deletions_done(
                f"{text.integer(result['rejeitadas_agora'])} exclusão(ões) "
                "rejeitada(s)."
            ),
        )

    # Lote
    def preview(self):
        self.main.run_task(
            "Revalidando o plano e preparando a prévia do lote",
            jobs.execution_preview,
            self.main.context.plan,
            limit=self.limit.value(),
            on_result=self._confirm_batch,
        )

    def _confirm_batch(self, preview):
        message = batch_message(preview)
        if not preview["total"]:
            self.main.dialogs.info(
                "Prévia do lote",
                f"{message}\n\nNenhuma operação aprovada e liberada para este lote.",
            )
            self.main.refresh()
            return
        if not self.main.dialogs.confirm(
            "Executar lote",
            f"{message}\n\nCódigo de confirmação do lote: {preview['confirmacao']}\n\n"
            "Executar grava no disco. Antes de cada operação o executor confere de "
            "novo a origem, o destino e a autorização da raiz.",
            "Executar lote",
        ):
            return
        uploads = False
        if preview["exige_sem_envios_pendentes"]:
            if not self._no_pending_uploads():
                return
            uploads = True
        self._start(
            "Executando o lote",
            jobs.execute_batch,
            self.main.context.plan,
            preview["confirmacao"],
            limit=self.limit.value(),
            no_pending_uploads=uploads,
            total=preview["total"],
        )

    def _no_pending_uploads(self):
        return self.main.dialogs.confirm(
            "Google Drive",
            "O lote escreve no espelho do Google Drive. Confira no ícone do cliente "
            "do Drive que não há envios pendentes antes de continuar.",
            "Não há envios pendentes",
        )

    def _start(self, description, fn, *args, total, **kwargs):
        self.cancel_event.clear()
        self._total = total
        started = self.main.run_task(
            description,
            fn,
            *args,
            stop_event=self.main.catalog.stop_event,
            cancel_event=self.cancel_event,
            on_result=self._batch_finished,
            on_progress=self._batch_progress,
            **kwargs,
        )
        if started:
            self.running = True
            self.progress.setText("Lote iniciado.")
            self.main._update_actions()

    def _batch_progress(self, value):
        self.progress.setText(
            f"Lote em andamento: {text.integer(value['iniciados'])} de "
            f"{text.integer(self._total)} item(ns) iniciados."
        )

    def _batch_finished(self, status):
        message = batch_result(status)
        self.progress.setText(message.splitlines()[0])
        self._select = status["execucao"]
        self.main.refresh()
        if status["problemas"] or status["tentativas_em_aberto"]:
            self.main.dialogs.info("Resultado do lote", message)
        else:
            self.main.status(message.splitlines()[0])

    def pause(self):
        if self.running:
            self.main.catalog.request_stop()
            self.progress.setText("Pausando depois da operação em curso…")

    def cancel_running(self):
        if self.running:
            self.cancel_event.set()
            self.progress.setText(
                "Cancelando depois da operação em curso. O resto fica sem executar…"
            )

    # Lotes executados
    def _batch_id(self):
        batch = self.selected_batch()
        return None if batch is None else batch["execucao"]

    def resume(self):
        batch = self.selected_batch()
        if batch is None:
            return
        if not self.main.dialogs.confirm(
            "Retomar lote",
            f"Retomar o lote {_short(batch['execucao'])}? As tentativas interrompidas "
            "são conferidas antes, e o lote continua do primeiro item pendente.",
            "Retomar",
        ):
            return
        uploads = False
        if batch["sincronizacao"] != "nao_se_aplica":
            if not self._no_pending_uploads():
                return
            uploads = True
        self._start(
            "Retomando o lote",
            jobs.resume_batch,
            batch["execucao"],
            no_pending_uploads=uploads,
            total=batch["itens"]["pendente"],
        )

    def cancel_batch(self):
        batch = self.selected_batch()
        if batch is None or not self.main.dialogs.confirm(
            "Cancelar lote",
            f"Encerrar o lote {_short(batch['execucao'])}? O que falta fica sem "
            "executar. O que já foi feito continua e pode ser revertido.",
            "Cancelar lote",
        ):
            return
        self.main.run_task(
            "Cancelando o lote",
            jobs.cancel_batch,
            batch["execucao"],
            on_result=self._batch_finished,
        )

    def recover(self):
        execution_id = self._batch_id()
        if execution_id is None:
            return

        def done(result):
            counts = {}
            for item in result["itens"]:
                counts[item["estado"]] = counts.get(item["estado"], 0) + 1
            self._select = execution_id
            self.main.refresh()
            self.main.dialogs.info(
                "Recuperação",
                "Tentativas conferidas, sem mover nada: "
                + _counts(counts)
                + (
                    ".\n\nItens em intervenção pendente precisam de conferência "
                    "manual, com o manifesto do lote."
                    if counts.get("intervencao")
                    else "."
                ),
            )

        self.main.run_task(
            "Recuperando o lote", jobs.recover_batch, execution_id, on_result=done
        )

    def reverse(self):
        execution_id = self._batch_id()
        if execution_id is None:
            return
        self.main.run_task(
            "Preparando a reversão",
            jobs.reverse_batch,
            execution_id,
            on_result=self._confirm_reverse,
        )

    def _confirm_reverse(self, preview):
        emptied = [item for item in preview["itens"] if item.get("lixeira_esvaziada")]
        lines = [
            f"Lote {_short(preview['execucao'])}",
            f"Arquivos movidos que voltam: {text.integer(preview['arquivos'])}",
            f"Transferências desfeitas: {text.integer(preview['transferencias'])}",
            f"Pastas movidas que voltam: {text.integer(preview['pastas_movidas'])}",
            f"Pastas criadas a remover se vazias: {text.integer(preview['pastas'])}",
            f"Restaurar da Lixeira: {text.integer(preview['restaurar_da_lixeira'])}",
        ]
        if preview["riscos"]:
            lines.append(f"Riscos: {_risks(preview['riscos'])}")
        if emptied:
            lines.append(
                f"{text.integer(len(emptied))} item(ns) já saíram da Lixeira e não "
                "podem ser restaurados pelo aplicativo."
            )
        lines.append("")
        lines.append(f"Código de confirmação da reversão: {preview['confirmacao']}")
        if not self.main.dialogs.confirm("Reverter lote", "\n".join(lines), "Reverter"):
            return
        self.main.run_task(
            "Revertendo o lote",
            jobs.reverse_batch,
            preview["execucao"],
            preview["confirmacao"],
            on_result=self._reversed,
        )

    def _reversed(self, result):
        counts = {}
        problems = []
        for item in result["itens"]:
            state = item.get("estado")
            counts[state] = counts.get(state, 0) + 1
            if state not in ("confirmada", "recuperada"):
                problems.append(
                    f"  {_named(item['tipo'])} · {_named(item.get('codigo') or state)}"
                )
        self._select = result["execucao"]
        self.main.refresh()
        message = "Reversão: " + _counts(counts) + "."
        if problems:
            self.main.dialogs.info(
                "Reversão", message + "\n\nNão revertidos:\n" + "\n".join(problems[:20])
            )
        else:
            self.main.status(message)

    def sync(self):
        execution_id = self._batch_id()
        if execution_id is None:
            return
        result = self.main.dialogs.choose(
            "Sincronização com o Drive",
            "O que o site do Google Drive mostra para as escritas deste lote?",
            [
                ("Confirmada: a nuvem reproduz o lote", "confirmada"),
                ("Divergente: algo não chegou ou chegou diferente", "divergente"),
            ],
            "Registrar",
        )
        if result is None:
            return
        self.main.run_task(
            "Registrando a sincronização",
            jobs.confirm_sync,
            execution_id,
            result,
            on_result=lambda _: self._after_batch(execution_id),
        )

    def _after_batch(self, execution_id):
        self._select = execution_id
        self.main.refresh()

    def check(self):
        execution_id = self._batch_id()
        if execution_id is None:
            return

        def done(summary):
            self._select = execution_id
            self.main.checks.select(summary["conferencia_id"])
            self.main.refresh()
            self.main.dialogs.info("Conferência do lote", check_message(summary))

        self.main.run_task(
            "Varrendo as raízes e conferindo o lote",
            jobs.check_batch,
            execution_id,
            on_result=done,
        )


# ---------------------------------------------------------------------------
# Conferência de transferência


def check_message(summary):
    results = summary["resultados"]
    lines = [
        (
            f"Conferência {summary['conferencia_id']} · {text.label(summary['modo'])}"
            f" · {text.label(summary['conclusao'])}"
        ),
        f"Origem: {summary['origem']['raiz']}",
        f"Destino: {summary['destino']['raiz']}",
        "",
        *(
            f"{text.label(key)}: {text.integer(value['itens'])} "
            f"({text.size(value['bytes'])})"
            for key, value in results.items()
            if value["itens"]
        ),
        "",
        f"Itens que pedem atenção: {text.integer(summary['problemas'])}",
    ]
    if summary["pendencias"]:
        lines.append("Pendências: " + ", ".join(map(_named, summary["pendencias"])))
    lines.append(summary["aviso"])
    return "\n".join(lines)


class TransferCheckPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.main = window
        self.checks = []
        self._select = None
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Confere se tudo o que estava na origem chegou ao destino. É somente "
            "leitura: varre as pastas por metadados e calcula o SHA-256 só para "
            "comparar conteúdo."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.folders_button = _button(
            "Conferir &duas pastas…", self.check_folders, primary=True
        )
        self.export_button = _button("E&xportar conferência…", self.export)
        self.deletions_button = _button(
            "Sugerir exclusão da origem já &transferida", self.suggest_deletions
        )
        _rows(
            layout,
            (self.folders_button, self.export_button),
            (self.deletions_button,),
        )
        self.table = _list_table(
            (
                "ID",
                "Modo",
                "Lote",
                "Criada",
                "Conclusão",
                "Problemas",
                "Origem",
                "Destino",
            ),
            "Conferências registradas",
        )
        self.table.itemSelectionChanged.connect(self._selected)
        layout.addWidget(self.table)
        self.summary = _summary_label("Resumo da conferência selecionada")
        layout.addWidget(self.summary)
        bar = QHBoxLayout()
        self.result = QComboBox()
        self.result.setAccessibleName("Filtro de resultado")
        self.result.addItem("Todos", None)
        for key in RESULTS:
            self.result.addItem(text.label(key), key)
        self.result.currentIndexChanged.connect(self._load_items)
        caption = QLabel("&Resultado")
        caption.setBuddy(self.result)
        bar.addWidget(caption)
        bar.addWidget(self.result)
        bar.addStretch(1)
        layout.addLayout(bar)
        self.items = PagedTableModel(
            window.catalog,
            (
                Column("posicao", "Nº", numeric=True, width=3),
                Column("resultado", "Resultado", _label, width=12),
                Column(
                    "motivo",
                    "Detalhe",
                    lambda value, row: _named(value) if value else "",
                ),
                Column("origem", "Origem", width=20),
                Column("destino", "Destino", width=20),
                Column(
                    "bytes",
                    "Tamanho",
                    lambda value, row: text.size(value),
                    numeric=True,
                ),
            ),
        )
        self.items.failed.connect(window.show_error)
        self.view = _table(self.items)
        self.view.setAccessibleName("Itens da conferência")
        layout.addWidget(self.view, 1)

    def set_catalog(self, catalog):
        self.items.set_catalog(catalog)
        self.checks = []
        _fill(self.table, [])

    def update_actions(self, busy, context):
        selected = self.selected_check() is not None
        self.folders_button.setEnabled(not busy)
        self.export_button.setEnabled(not busy and selected)
        self.deletions_button.setEnabled(
            not busy and selected and context.plan is not None
        )

    def set_context(self, _context):
        self.main.catalog.read(
            jobs.list_checks, on_result=self._checks, on_error=self.main.show_error
        )

    def select(self, check_id):
        self._select = check_id

    def _checks(self, checks):
        current = self._select or (self.selected_check() or {}).get("conferencia_id")
        self._select = None
        self.checks = checks
        self.table.blockSignals(True)
        _fill(
            self.table,
            [
                (
                    str(check["conferencia_id"]),
                    text.label(check["modo"]),
                    _short(check["execucao_id"]) if check["execucao_id"] else "—",
                    text.local_time(check["criada_em"]),
                    text.label(check["conclusao"]),
                    text.integer(check["problemas"]),
                    check["raiz_origem"],
                    check["raiz_destino"],
                )
                for check in checks
            ],
        )
        self.table.blockSignals(False)
        ids = [check["conferencia_id"] for check in checks]
        if current in ids:
            self.table.selectRow(ids.index(current))
        self._selected()

    def selected_check(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows or rows[0].row() >= len(self.checks):
            return None
        return self.checks[rows[0].row()]

    def _selected(self):
        self.main._update_actions()
        check = self.selected_check()
        if check is None:
            self.summary.setText("")
            self.items.clear()
            return
        self.main.catalog.read(
            jobs.check_summary,
            check["conferencia_id"],
            on_result=lambda summary: self.summary.setText(
                check_message(summary).replace("\n\n", "\n")
            ),
            on_error=self.main.show_error,
        )
        self._load_items()

    def _load_items(self):
        check = self.selected_check()
        if check is None:
            return
        self.items.set_query(
            jobs.check_page,
            0,
            check_id=check["conferencia_id"],
            result=self.result.currentData(),
        )

    def check_folders(self):
        source = self.main.dialogs.open_directory("Origem da conferência")
        if source is None:
            return
        destination = self.main.dialogs.open_directory("Destino da conferência")
        if destination is None:
            return

        def done(summary):
            self.select(summary["conferencia_id"])
            self.main.refresh()
            self.main.dialogs.info("Conferência entre pastas", check_message(summary))

        self.main.run_task(
            "Varrendo e conferindo as duas pastas",
            jobs.check_folders,
            source,
            destination,
            on_result=done,
        )

    def export(self):
        check = self.selected_check()
        if check is None:
            return
        options = self.main.dialogs.export_options()
        if options is None:
            return
        kind, output = options
        self.main.run_task(
            "Exportando a conferência",
            jobs.export_check,
            check["conferencia_id"],
            kind,
            output,
            on_result=lambda result: self.main.dialogs.info(
                "Exportação concluída",
                f"{result['formato'].upper()}:\n{result['arquivo']}",
            ),
        )

    def suggest_deletions(self):
        check = self.selected_check()
        plan = self.main.context.plan
        if check is None or plan is None:
            return
        if not self.main.dialogs.confirm(
            "Origem já transferida",
            f"Sugerir, no plano {plan}, a exclusão dos itens de origem que a "
            f"conferência {check['conferencia_id']} achou presentes iguais pelo "
            "SHA-256? As sugestões ainda precisam de aprovação na aba Execução.",
            "Sugerir",
        ):
            return
        self.main.run_task(
            "Sugerindo a exclusão da origem transferida",
            jobs.deletions_from_check,
            plan,
            check["conferencia_id"],
            on_result=lambda result: (
                self.main.status(
                    "Exclusões sugeridas: " + _counts(result["sugeridas_agora"]) + "."
                ),
                self.main.refresh(),
            ),
        )
