"""Tarefas de trabalho chamadas pela interface, sem dependência de Qt.

Cada função recebe a conexão da thread de trabalho como primeiro argumento.
Só as tarefas de lote (executar, retomar e reverter) escrevem no disco, e
apenas pelo executor, em raízes autorizadas e com o código da prévia. As
demais gravam só no catálogo ou leem metadados.
"""

import time

from .. import roots
from ..catalog import transaction
from ..classification.config import load_revision
from ..classification.service import classify_inventory
from ..exports import export_plan
from ..inventory import import_map, register_root_path, resume_scan, start_scan
from ..planning import simulation
from ..planning.duplicates import duplicate_report
from ..reports import inventory_report

PROGRESS_INTERVAL = 0.25  # No máximo quatro atualizações por segundo.


def operator_name():
    import win32api

    return win32api.GetUserName()


def _scan_progress(db, run_id):
    row = db.execute(
        """
        SELECT (SELECT count(*) FROM items WHERE run_id = ?) AS items,
               (SELECT count(*) FROM scan_queue WHERE run_id = ?) AS pending
        """,
        (run_id, run_id),
    ).fetchone()
    return {
        "inventario_id": run_id,
        "itens": row["items"],
        "pastas_pendentes": row["pending"],
    }


def _run_scan(db, run_id, stop_event, report):
    last = 0.0

    def should_stop():
        nonlocal last
        now = time.monotonic()
        if report is not None and now - last >= PROGRESS_INTERVAL:
            last = now
            report(_scan_progress(db, run_id))
        return stop_event.is_set()

    state = resume_scan(db, run_id, should_stop=should_stop)
    result = inventory_report(db, run_id)
    result["pausada"] = state == "pausada"
    return result


def scan(db, root, *, stop_event, report=None):
    run_id = start_scan(db, root)
    return _run_scan(db, run_id, stop_event, report)


def resume(db, *, stop_event, report=None):
    with transaction(db, write=False):
        row = db.execute(
            "SELECT id FROM scan_runs WHERE status = 'em_andamento' AND kind = 'varredura'"
        ).fetchone()
    if row is None:
        raise ValueError("Não há varredura pendente neste catálogo.")
    return _run_scan(db, row["id"], stop_event, report)


def detect_root(_db, path):
    """Perfil do volume da pasta escolhida, para a confirmação na tela."""
    return roots.detect_profile(path)


def list_roots(db):
    return roots.list_roots(db)


def register_root(db, path):
    return roots.get_root(db, register_root_path(db, path))


def refresh_root(db, root_id):
    return roots.refresh_root(db, root_id)


def authorize_root(db, root_id, recovery, note=None):
    return roots.authorize_execution(
        db, root_id, recovery=recovery, note=note, operator=operator_name()
    )


def revoke_root(db, root_id):
    return roots.revoke_execution(db, root_id, operator=operator_name())


def declare_root(db, root_id, synchronized):
    return roots.declare_sync(db, root_id, synchronized, operator=operator_name())


def import_txt(db, path, encoding=None):
    run_id = import_map(db, path, encoding=encoding)
    return inventory_report(db, run_id)


def classify(db, inventory_id, *, rules=None, register=None):
    revision = load_revision(directory=rules, register_path=register)
    return classify_inventory(db, inventory_id, revision)


def simulate(db, classification_id, *, states, kinds, destination=None):
    return simulation.create_plan(
        db, classification_id, states=states, kinds=kinds, destination=destination
    )


def duplicates(
    db, classification_id, *, calculate=False, byte_limit=None, file_limit=None
):
    report = duplicate_report(
        db,
        classification_id,
        calculate=calculate,
        byte_limit=byte_limit,
        file_limit=file_limit,
        limit=1,
    )
    return {
        "classificacao_id": classification_id,
        "totais": report["totais"],
        "leitura": report["leitura"],
    }


def revalidate(db, plan_id):
    return simulation.revalidate(db, plan_id)


def approve_preview(db, plan_id, operation_ids):
    return simulation.approve(
        db, plan_id, operation_ids, confirm=None, operator=operator_name()
    )


def approve(db, plan_id, operation_ids, token):
    return simulation.approve(
        db, plan_id, operation_ids, confirm=token, operator=operator_name()
    )


def reject(db, plan_id, operation_ids):
    return simulation.reject(db, plan_id, operation_ids, operator=operator_name())


def adjust(db, plan_id, operation_id, destination):
    return simulation.adjust(
        db, plan_id, operation_id, destination, operator=operator_name()
    )


def export(db, plan_id, kind, output=None):
    return export_plan(db, plan_id, kind, output)


def rules_summary(_db, *, rules=None, register=None):
    """Valida os YAMLs e compara com as regras padrão. Não grava no catálogo."""
    from ..browse import describe_revision

    revision = load_revision(directory=rules, register_path=register)
    return describe_revision(revision, baseline=load_revision())


def review_suggestions(
    db, classification_id, paths, action, *, category=None, target=None, note=None
):
    """Revisão de propostas. ``None`` em categoria ou destino mantém o valor atual."""
    from ..classification.review import KEEP, review

    return review(
        db,
        classification_id,
        paths,
        action,
        operator=operator_name(),
        category=KEEP if category is None else category,
        target=KEEP if target is None else target,
        note=note,
    )


# Exclusões pela Lixeira (SPEC §8.5) ---------------------------------------------


def suggest_deletions(db, plan_id):
    from ..planning import deletions

    return deletions.suggest(db, plan_id, operator=operator_name())


def mark_deletions(db, plan_id, paths, note):
    from ..planning import deletions

    return deletions.mark(db, plan_id, paths, note=note, operator=operator_name())


def deletions_from_check(db, plan_id, check_id):
    from ..planning import deletions

    return deletions.from_transfer_check(
        db, plan_id, check_id, operator=operator_name()
    )


def approve_deletions(db, plan_id, deletion_ids, token=None):
    """Sem ``token``, devolve a prévia com a lista e o volume para a Lixeira."""
    from ..planning import deletions

    return deletions.approve(
        db, plan_id, deletion_ids, confirm=token, operator=operator_name()
    )


def reject_deletions(db, plan_id, deletion_ids):
    from ..planning import deletions

    return deletions.reject(db, plan_id, deletion_ids, operator=operator_name())


# Execução do plano (SPEC §8.3 a §8.7) -------------------------------------------


def _control(stop_event, cancel_event, report):
    """Chamado pelo executor antes de cada item do lote.

    Pausar usa o mesmo sinal da varredura, que também é dado ao fechar a
    janela. A operação em curso sempre termina antes.
    """
    started = 0
    last = 0.0

    def control():
        nonlocal started, last
        now = time.monotonic()
        if report is not None and now - last >= PROGRESS_INTERVAL:
            last = now
            report({"iniciados": started})
        started += 1
        if cancel_event.is_set():
            return "cancelar"
        if stop_event.is_set():
            return "pausar"
        return None

    return control


def execution_preview(db, plan_id, *, limit):
    from .. import execution

    return execution.preview(db, plan_id, limit=limit)


def execute_batch(
    db,
    plan_id,
    confirm,
    *,
    limit,
    no_pending_uploads,
    stop_event,
    cancel_event,
    report=None,
):
    from .. import execution

    return execution.execute(
        db,
        plan_id,
        confirm=confirm,
        operator=operator_name(),
        limit=limit,
        no_pending_uploads=no_pending_uploads,
        control=_control(stop_event, cancel_event, report),
    )


def resume_batch(
    db, execution_id, *, no_pending_uploads, stop_event, cancel_event, report=None
):
    from .. import execution

    return execution.resume(
        db,
        execution_id,
        operator=operator_name(),
        no_pending_uploads=no_pending_uploads,
        control=_control(stop_event, cancel_event, report),
    )


def cancel_batch(db, execution_id):
    from .. import execution

    return execution.cancel(db, execution_id)


def recover_batch(db, execution_id):
    from .. import execution

    return execution.recover(db, execution_id)


def reverse_batch(db, execution_id, confirm=None):
    """Sem ``confirm``, devolve a prévia da reversão com o código."""
    from .. import execution

    return execution.reverse(
        db, execution_id, confirm=confirm, operator=operator_name()
    )


def confirm_sync(db, execution_id, result):
    from .. import execution

    return execution.confirm_sync(
        db, execution_id, result=result, operator=operator_name()
    )


def list_batches(db, plan_id):
    from .. import execution

    return execution.list_executions(db, plan_id)


def batch_journal(db, execution_id):
    from .. import execution

    return execution.journal(db, execution_id)


# Conferência de transferência (SPEC §8.8) ---------------------------------------


def check_batch(db, execution_id):
    from .. import transfer

    return transfer.check_execution(db, execution_id)


def check_folders(db, source, destination):
    from .. import transfer

    return transfer.check_folders(db, source, destination)


def list_checks(db):
    from .. import transfer

    return transfer.list_checks(db)


def check_summary(db, check_id):
    from .. import transfer

    return transfer.check_summary(db, check_id)


def check_page(db, check_id, *, result=None, after=0, limit=50):
    from .. import transfer

    return transfer.check_page(db, check_id, after=after, limit=limit, result=result)


def export_check(db, check_id, kind, output=None):
    from ..exports import export_transfer_check

    return export_transfer_check(db, check_id, kind, output)
