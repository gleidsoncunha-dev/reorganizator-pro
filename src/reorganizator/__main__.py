import argparse
import importlib.util
import os
import sqlite3
import sys
from pathlib import Path

from . import __version__

STATES = ("alta", "conferencia", "manual")
KINDS = ("arquivo", "diretorio")
SITUATIONS = (
    "liberada",
    "bloqueada",
    "pendente",
    "aprovada",
    "rejeitada",
    "revalidacao_pendente",
)
FORMATS = ("csv", "json", "xlsx")
# Repete transfer.RESULTS para montar a ajuda sem carregar o pywin32.
TRANSFER_RESULTS = (
    "presente_igual",
    "presente_diferente",
    "ausente_no_destino",
    "so_no_destino",
    "ficou_para_tras",
    "origem_ainda_presente",
    "na_lixeira",
    "nao_conferido",
)
REVIEW_ACTIONS = ("aceitar", "rejeitar", "corrigir", "propor_regra")
PLANNING = (
    "simular",
    "plano",
    "revalidar",
    "aprovar",
    "rejeitar",
    "ajustar",
    "exportar",
)


def _parser():
    parser = argparse.ArgumentParser(
        description="Reorganizator Pro — inventário, classificação e simulação somente leitura"
    )
    parser.add_argument(
        "--versao",
        "--version",
        action="version",
        version=f"Reorganizator Pro {__version__}",
    )
    parser.add_argument(
        "--catalogo", type=Path, help="Pasta local protegida do catálogo"
    )
    parser.add_argument("--formato", choices=("json", "csv"), default="json")
    commands = parser.add_subparsers(dest="comando", required=True)
    import_parser = commands.add_parser(
        "importar", help="Importar um mapa ASCII do comando TREE /A"
    )
    import_parser.add_argument("mapa", type=Path)
    import_parser.add_argument(
        "--codificacao",
        choices=("utf-8", "utf-8-sig", "cp1252", "oem"),
        help="Codificação do mapa, caso a detecção automática seja ambígua",
    )
    scan_parser = commands.add_parser(
        "varrer", help="Varrer uma origem Windows autorizada"
    )
    scan_parser.add_argument("origem", type=Path)
    commands.add_parser("retomar", help="Retomar a varredura pendente do catálogo")
    report_parser = commands.add_parser(
        "relatorio", help="Exibir o resumo agregado de um inventário"
    )
    report_parser.add_argument("id", type=int)
    compare_parser = commands.add_parser(
        "comparar", help="Comparar duas varreduras encerradas da mesma origem"
    )
    compare_parser.add_argument("base", type=int, help="ID da varredura anterior")
    compare_parser.add_argument(
        "recente", type=int, help="ID da varredura mais recente"
    )
    classify_parser = commands.add_parser(
        "classificar", help="Classificar um inventário concluído"
    )
    classify_parser.add_argument("id", type=int)
    classify_parser.add_argument(
        "--cadastro", type=Path, help="Arquivo YAML de clientes e vínculos"
    )
    classify_parser.add_argument(
        "--regras", type=Path, help="Pasta com os três arquivos YAML de regras"
    )
    suggestions_parser = commands.add_parser(
        "sugestoes", help="Consultar propostas e evidências de classificação"
    )
    suggestions_parser.add_argument("id", type=int)
    suggestions_parser.add_argument("--limite", type=int, default=50)
    suggestions_parser.add_argument(
        "--apos", default="", help="Cursor retornado pela consulta anterior"
    )
    suggestions_parser.add_argument(
        "--estado", choices=("alta", "conferencia", "manual")
    )
    review_parser = commands.add_parser(
        "revisar",
        help="Aceitar, rejeitar ou corrigir propostas, ou propor revisão de regra",
    )
    review_parser.add_argument("id", type=int, help="ID da classificação")
    review_parser.add_argument("--acao", choices=REVIEW_ACTIONS, required=True)
    review_parser.add_argument(
        "--caminho",
        action="append",
        required=True,
        help="Caminho de origem da proposta. Repita para revisar em lote",
    )
    review_parser.add_argument("--categoria", help="Nova categoria (corrigir)")
    review_parser.add_argument("--destino", help="Novo destino relativo (corrigir)")
    review_parser.add_argument("--nota", help="Descrição da revisão de regra")
    duplicates_parser = commands.add_parser(
        "duplicidades", help="Consultar indícios de duplicidade e evidência de hash"
    )
    duplicates_parser.add_argument("id", type=int)
    duplicates_parser.add_argument(
        "--calcular-hash",
        action="store_true",
        help="Autorizar leitura limitada de arquivos locais elegíveis",
    )
    duplicates_parser.add_argument("--limite-bytes", type=int)
    duplicates_parser.add_argument("--limite-arquivos", type=int)
    duplicates_parser.add_argument(
        "--limite", type=int, default=50, help="Grupos por categoria e página"
    )
    duplicates_parser.add_argument("--pagina", type=int, default=1)
    simulate_parser = commands.add_parser(
        "simular", help="Gerar um plano simulado a partir de uma classificação"
    )
    simulate_parser.add_argument("id", type=int, help="ID da classificação")
    simulate_parser.add_argument(
        "--estados",
        type=_choices(STATES),
        default=("alta", "conferencia"),
        help="Estados de proposta separados por vírgula",
    )
    simulate_parser.add_argument(
        "--tipos",
        type=_choices(KINDS),
        default=("arquivo",),
        help="arquivo, diretorio ou ambos separados por vírgula",
    )
    simulate_parser.add_argument(
        "--destino", type=Path, help="Raiz de destino. Padrão: a raiz da origem"
    )
    plan_parser = commands.add_parser(
        "plano", help="Consultar resumo e operações de um plano"
    )
    plan_parser.add_argument("id", type=int, help="ID do plano")
    plan_parser.add_argument("--limite", type=int, default=50)
    plan_parser.add_argument("--apos", type=int, default=0)
    plan_parser.add_argument("--situacao", choices=SITUATIONS)
    revalidate_parser = commands.add_parser(
        "revalidar", help="Conferir novamente origem, destino e conflitos do plano"
    )
    revalidate_parser.add_argument("id", type=int, help="ID do plano")
    for name, text in (
        ("aprovar", "Aprovar operações liberadas da revisão atual do plano"),
        ("rejeitar", "Rejeitar operações do plano"),
    ):
        review_parser = commands.add_parser(name, help=text)
        review_parser.add_argument("id", type=int, help="ID do plano")
        selection = review_parser.add_mutually_exclusive_group(required=True)
        selection.add_argument(
            "--operacoes", type=_ids, help="IDs separados por vírgula"
        )
        selection.add_argument("--todas", action="store_true")
        if name == "aprovar":
            review_parser.add_argument(
                "--confirmar",
                metavar="REVISAO_PLANO",
                help="Código revisao_plano exibido na prévia",
            )
    adjust_parser = commands.add_parser(
        "ajustar", help="Ajustar o destino de uma operação dentro da raiz de destino"
    )
    adjust_parser.add_argument("id", type=int, help="ID do plano")
    adjust_parser.add_argument("operacao", type=int)
    adjust_parser.add_argument("--destino", required=True)
    export_parser = commands.add_parser(
        "exportar", help="Exportar o plano em CSV, JSON ou XLSX"
    )
    export_parser.add_argument("id", type=int, help="ID do plano")
    export_parser.add_argument("--tipo", choices=FORMATS, default="xlsx")
    export_parser.add_argument(
        "--saida", type=Path, help="Arquivo novo em pasta local protegida"
    )
    _deletions_parser(commands)
    _roots_parser(commands)
    _execution_parser(commands)
    _transfer_parser(commands)
    if lab_available():
        _lab_parser(commands)
    return parser


def _deletions_parser(commands):
    deletions = commands.add_parser(
        "exclusoes", help="Sugerir, marcar e aprovar exclusões pela Lixeira"
    )
    actions = deletions.add_subparsers(dest="acao_exclusao", required=True)
    suggest = actions.add_parser(
        "sugerir", help="Sugerir resíduos, cópias exatas e pastas que ficam vazias"
    )
    suggest.add_argument("id", type=int, help="ID do plano")
    mark = actions.add_parser(
        "marcar", help="Marcar arquivos ou pastas para exclusão, com motivo"
    )
    mark.add_argument("id", type=int, help="ID do plano")
    mark.add_argument(
        "--caminho",
        action="append",
        required=True,
        help="Caminho relativo à raiz de origem. Repita para marcar vários",
    )
    mark.add_argument("--nota", required=True, help="Motivo da exclusão")
    transferred = actions.add_parser(
        "transferidas",
        help="Sugerir a exclusão da origem já transferida, pela conferência",
    )
    transferred.add_argument("id", type=int, help="ID do plano")
    transferred.add_argument(
        "--conferencia", type=int, required=True, help="ID da conferência entre pastas"
    )
    transferred.add_argument(
        "--caminho",
        action="append",
        help="Caminho relativo à raiz de origem do plano. Sem ele, todos os iguais",
    )
    listing = actions.add_parser("listar", help="Consultar as exclusões do plano")
    listing.add_argument("id", type=int, help="ID do plano")
    listing.add_argument("--limite", type=int, default=50)
    listing.add_argument("--apos", type=int, default=0)
    listing.add_argument("--situacao", choices=SITUATIONS)
    for name, text in (
        ("aprovar", "Aprovar exclusões liberadas, separado das movimentações"),
        ("rejeitar", "Rejeitar exclusões do plano"),
    ):
        review = actions.add_parser(name, help=text)
        review.add_argument("id", type=int, help="ID do plano")
        selection = review.add_mutually_exclusive_group(required=True)
        selection.add_argument(
            "--exclusoes", type=_ids, help="IDs separados por vírgula"
        )
        selection.add_argument("--todas", action="store_true")
        if name == "aprovar":
            review.add_argument(
                "--confirmar",
                metavar="REVISAO_EXCLUSOES",
                help="Código revisao_exclusoes exibido na prévia",
            )


def _roots_parser(commands):
    roots = commands.add_parser(
        "raizes", help="Perfil do volume e autorização de execução por raiz"
    )
    actions = roots.add_subparsers(dest="acao_raiz", required=True)
    actions.add_parser("listar", help="Listar as raízes registradas")
    register = actions.add_parser(
        "registrar", help="Registrar uma pasta e detectar o perfil do volume"
    )
    register.add_argument("caminho", type=Path)
    check = actions.add_parser(
        "conferir", help="Conferir de novo, no disco, o perfil de uma raiz"
    )
    check.add_argument("id", type=int)
    authorize = actions.add_parser(
        "autorizar", help="Autorizar a execução de planos aprovados na raiz"
    )
    authorize.add_argument("id", type=int)
    authorize.add_argument(
        "--recuperacao",
        choices=("backup_independente", "lixeira_drive", "outro"),
        required=True,
        help="Como os arquivos serão recuperados se algo der errado",
    )
    authorize.add_argument(
        "--nota", help="Descrição da recuperação (obrigatória em outro)"
    )
    revoke = actions.add_parser("revogar", help="Revogar a autorização de execução")
    revoke.add_argument("id", type=int)
    declare = actions.add_parser(
        "declarar",
        help="Informar se uma raiz NTFS local em dúvida é sincronizada pelo Drive",
    )
    declare.add_argument("id", type=int)
    declare.add_argument("--sincronizada", choices=("sim", "nao"), required=True)


def _execution_parser(commands):
    execution = commands.add_parser(
        "execucao", help="Executar planos aprovados em raízes autorizadas"
    )
    actions = execution.add_subparsers(dest="acao_execucao", required=True)
    for name, text in (
        ("previa", "Revalidar o plano e mostrar o lote, sem escrever"),
        ("executar", "Executar o lote confirmado pelo código da prévia"),
    ):
        batch = actions.add_parser(name, help=text)
        batch.add_argument("plano", type=int, help="ID do plano")
        batch.add_argument("--operacoes", type=_ids, help="IDs separados por vírgula")
        batch.add_argument(
            "--exclusoes",
            type=_ids,
            help="IDs de exclusões aprovadas. Sem --operacoes, entram todas",
        )
        batch.add_argument(
            "--limite", type=int, default=500, help="Operações por lote (até 5000)"
        )
        if name == "executar":
            batch.add_argument("--confirmar", required=True, help="Código da prévia")
            batch.add_argument(
                "--sem-envios-pendentes",
                action="store_true",
                help="Confirma que o cliente do Drive não tem envios pendentes",
            )
    resume = actions.add_parser("retomar", help="Recuperar e continuar um lote")
    resume.add_argument("execucao")
    resume.add_argument("--sem-envios-pendentes", action="store_true")
    cancel = actions.add_parser(
        "cancelar", help="Encerrar um lote sem executar o resto"
    )
    cancel.add_argument("execucao")
    recovery = actions.add_parser(
        "recuperar", help="Conferir tentativas interrompidas, sem mover nada"
    )
    recovery.add_argument("execucao", nargs="?")
    reverse = actions.add_parser("reverter", help="Desfazer as escritas de um lote")
    reverse.add_argument("execucao")
    reverse.add_argument("--entradas", help="IDs do journal separados por vírgula")
    reverse.add_argument("--confirmar", help="Código da prévia da reversão")
    state = actions.add_parser("situacao", help="Situação de um lote ou dos lotes")
    state.add_argument("execucao", nargs="?")
    state.add_argument("--plano", type=int)
    journal = actions.add_parser("journal", help="Consultar o journal de um lote")
    journal.add_argument("execucao")
    journal.add_argument("--apos", type=int, default=0)
    sync = actions.add_parser(
        "conferir-sincronizacao", help="Registrar o que o operador viu no site do Drive"
    )
    sync.add_argument("execucao")
    sync.add_argument(
        "--resultado", choices=("confirmada", "divergente"), required=True
    )
    sync.add_argument("--ate", type=int, help="Último seq conferido do journal")


def _transfer_parser(commands):
    check = commands.add_parser(
        "conferencia",
        help="Conferir se o que estava na origem chegou ao destino (somente leitura)",
    )
    actions = check.add_subparsers(dest="acao_conferencia", required=True)

    def limits(parser):
        parser.add_argument(
            "--limite-bytes", type=int, help="Orçamento de leitura para o SHA-256"
        )
        parser.add_argument(
            "--limite-arquivos", type=int, help="Máximo de arquivos lidos para o hash"
        )

    folders = actions.add_parser(
        "pastas", help="Varrer agora duas pastas e conferir a origem no destino"
    )
    folders.add_argument("origem", type=Path)
    folders.add_argument("destino", type=Path)
    limits(folders)
    scans = actions.add_parser(
        "varreduras", help="Conferir duas varreduras encerradas de pastas diferentes"
    )
    scans.add_argument("origem", type=int, help="ID da varredura de origem")
    scans.add_argument("destino", type=int, help="ID da varredura de destino")
    limits(scans)
    batch = actions.add_parser(
        "lote", help="Conferir um lote executado contra uma varredura nova"
    )
    batch.add_argument("execucao", help="ID do lote")
    batch.add_argument(
        "--varredura-origem",
        type=int,
        help="Varredura da raiz de origem feita depois do lote. Sem ela, varre agora",
    )
    batch.add_argument(
        "--varredura-destino", type=int, help="Varredura da raiz de destino"
    )
    limits(batch)
    summary = actions.add_parser("resumo", help="Resumo de uma conferência")
    summary.add_argument("id", type=int)
    listing = actions.add_parser("itens", help="Itens de uma conferência")
    listing.add_argument("id", type=int)
    listing.add_argument("--resultado", choices=TRANSFER_RESULTS)
    listing.add_argument("--limite", type=int, default=50)
    listing.add_argument("--apos", type=int, default=0)
    history = actions.add_parser("listar", help="Conferências registradas")
    history.add_argument("--execucao", help="Só as de um lote")
    export = actions.add_parser(
        "exportar", help="Exportar a conferência em CSV, JSON ou XLSX"
    )
    export.add_argument("id", type=int)
    export.add_argument("--tipo", choices=FORMATS, default="xlsx")
    export.add_argument(
        "--saida", type=Path, help="Arquivo novo em pasta local protegida"
    )


def lab_available():
    """O executável distribuído da 0.1.0 não inclui o laboratório de migração."""
    return importlib.util.find_spec("reorganizator.planning.migration") is not None


def _lab_parser(commands):
    migration = commands.add_parser(
        "laboratorio-migracao", help="Homologar migração em arquivos fictícios"
    )
    actions = migration.add_subparsers(dest="acao_migracao", required=True)
    prepare = actions.add_parser(
        "preparar", help="Criar um laboratório e um plano fictícios"
    )
    prepare.add_argument(
        "--drive",
        type=Path,
        help="Pasta autorizada no Google Drive para computador. Sem ela, NTFS local",
    )
    execute = actions.add_parser("executar", help="Mover operações aprovadas")
    execute.add_argument("laboratorio", help="ID gerado pelo comando preparar")
    execute.add_argument("id", type=int, help="ID do plano")
    execute.add_argument("--operacoes", type=_ids, required=True)
    execute.add_argument("--confirmar", help="Código da prévia do mesmo lote")
    recovery = actions.add_parser("recuperar", help="Conferir tentativas interrompidas")
    recovery.add_argument("laboratorio")
    reverse = actions.add_parser("reverter", help="Reverter execuções confirmadas")
    reverse.add_argument("laboratorio")
    reverse.add_argument(
        "--execucoes", required=True, help="IDs do journal separados por vírgula"
    )
    reverse.add_argument("--confirmar", help="Código da prévia do mesmo lote")
    sync = actions.add_parser(
        "conferir-sincronizacao",
        help="Registrar o que o operador viu no site do Drive",
    )
    sync.add_argument("laboratorio")
    sync.add_argument(
        "--resultado", choices=("confirmada", "divergente"), required=True
    )
    sync.add_argument("--ate", type=int, help="Último seq conferido do journal")
    journal = actions.add_parser("journal", help="Consultar o registro de migração")
    journal.add_argument("laboratorio")
    journal.add_argument("--apos", type=int, default=0)


def _choices(allowed):
    def parse(value):
        items = tuple(dict.fromkeys(part.strip() for part in value.split(",")))
        if not items or set(items) - set(allowed):
            raise argparse.ArgumentTypeError("use: " + ", ".join(allowed))
        return items

    return parse


def _ids(value):
    try:
        ids = [int(part) for part in value.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError("use IDs numéricos separados por vírgula")
    if not ids or min(ids) < 1:
        raise argparse.ArgumentTypeError("use IDs positivos")
    return ids


def _operator():
    import win32api

    return win32api.GetUserName()


def _planning_report(db, args):
    from .planning import simulation

    if args.comando == "simular":
        return simulation.create_plan(
            db,
            args.id,
            states=args.estados,
            kinds=args.tipos,
            destination=args.destino,
        )
    if args.comando == "plano":
        return simulation.plan_page(
            db, args.id, after=args.apos, limit=args.limite, situation=args.situacao
        )
    if args.comando == "revalidar":
        return simulation.revalidate(db, args.id)
    if args.comando == "aprovar":
        return simulation.approve(
            db,
            args.id,
            None if args.todas else args.operacoes,
            confirm=args.confirmar,
            operator=_operator(),
        )
    if args.comando == "rejeitar":
        return simulation.reject(
            db, args.id, None if args.todas else args.operacoes, operator=_operator()
        )
    if args.comando == "ajustar":
        return simulation.adjust(
            db, args.id, args.operacao, args.destino, operator=_operator()
        )
    from .exports import export_plan

    return export_plan(db, args.id, args.tipo, args.saida)


def _classification_report(db, args):
    if args.formato != "json":
        raise ValueError("Os comandos de classificação e duplicidades usam JSON.")
    if args.comando == "classificar":
        from .classification.config import load_revision
        from .classification.service import classify_inventory

        revision = load_revision(directory=args.regras, register_path=args.cadastro)
        return classify_inventory(db, args.id, revision)
    if args.comando == "revisar":
        from .classification.review import KEEP, review

        return review(
            db,
            args.id,
            args.caminho,
            args.acao,
            operator=_operator(),
            category=KEEP if args.categoria is None else args.categoria,
            target=KEEP if args.destino is None else args.destino,
            note=args.nota,
        )
    if args.comando == "sugestoes":
        from .classification.service import suggestions_page

        return suggestions_page(
            db, args.id, after=args.apos, limit=args.limite, state=args.estado
        )
    from .planning.duplicates import duplicate_report

    return duplicate_report(
        db,
        args.id,
        calculate=args.calcular_hash,
        byte_limit=args.limite_bytes,
        file_limit=args.limite_arquivos,
        limit=args.limite,
        page=args.pagina,
    )


def _deletions_report(db, args):
    from .planning import deletions

    action = args.acao_exclusao
    if action == "sugerir":
        return deletions.suggest(db, args.id, operator=_operator())
    if action == "marcar":
        return deletions.mark(
            db, args.id, args.caminho, note=args.nota, operator=_operator()
        )
    if action == "transferidas":
        return deletions.from_transfer_check(
            db, args.id, args.conferencia, args.caminho, operator=_operator()
        )
    if action == "listar":
        return deletions.deletion_page(
            db, args.id, after=args.apos, limit=args.limite, situation=args.situacao
        )
    selected = None if args.todas else args.exclusoes
    if action == "aprovar":
        return deletions.approve(
            db, args.id, selected, confirm=args.confirmar, operator=_operator()
        )
    return deletions.reject(db, args.id, selected, operator=_operator())


def _roots_report(db, args):
    from . import roots
    from .inventory import register_root_path

    if args.formato != "json":
        raise ValueError("Os comandos de raízes respondem em JSON.")
    action = args.acao_raiz
    if action == "listar":
        return {"raizes": roots.list_roots(db)}
    if action == "registrar":
        return roots.get_root(db, register_root_path(db, args.caminho))
    if action == "conferir":
        return roots.refresh_root(db, args.id)
    if action == "autorizar":
        return roots.authorize_execution(
            db,
            args.id,
            recovery=args.recuperacao,
            note=args.nota,
            operator=_operator(),
        )
    if action == "revogar":
        return roots.revoke_execution(db, args.id, operator=_operator())
    return roots.declare_sync(
        db, args.id, args.sincronizada == "sim", operator=_operator()
    )


def _execution_report(db, args):
    from . import execution

    action = args.acao_execucao
    if action == "previa":
        return execution.preview(
            db,
            args.plano,
            args.operacoes,
            limit=args.limite,
            deletion_ids=args.exclusoes,
        )
    if action == "executar":
        return execution.execute(
            db,
            args.plano,
            args.operacoes,
            confirm=args.confirmar,
            operator=_operator(),
            limit=args.limite,
            no_pending_uploads=args.sem_envios_pendentes,
            deletion_ids=args.exclusoes,
        )
    if action == "retomar":
        return execution.resume(
            db,
            args.execucao,
            operator=_operator(),
            no_pending_uploads=args.sem_envios_pendentes,
        )
    if action == "cancelar":
        return execution.cancel(db, args.execucao)
    if action == "recuperar":
        return execution.recover(db, args.execucao)
    if action == "reverter":
        entries = args.entradas.split(",") if args.entradas else None
        return execution.reverse(
            db, args.execucao, entries, confirm=args.confirmar, operator=_operator()
        )
    if action == "situacao":
        if args.execucao:
            return execution.status(db, args.execucao)
        return {"execucoes": execution.list_executions(db, args.plano)}
    if action == "journal":
        return execution.journal(db, args.execucao, after=args.apos)
    return execution.confirm_sync(
        db, args.execucao, result=args.resultado, through=args.ate, operator=_operator()
    )


def _transfer_report(db, args):
    from . import transfer
    from .exports import export_transfer_check

    action = args.acao_conferencia
    limits = {
        key: value
        for key, value in (
            ("byte_limit", getattr(args, "limite_bytes", None)),
            ("file_limit", getattr(args, "limite_arquivos", None)),
        )
        if value is not None
    }
    if action == "pastas":
        return transfer.check_folders(db, args.origem, args.destino, **limits)
    if action == "varreduras":
        return transfer.compare_folders(db, args.origem, args.destino, **limits)
    if action == "lote":
        if args.varredura_origem is None:
            if args.varredura_destino is not None:
                raise ValueError("Informe também a varredura da raiz de origem.")
            return transfer.check_execution(db, args.execucao, **limits)
        return transfer.compare_execution(
            db,
            args.execucao,
            args.varredura_origem,
            args.varredura_destino,
            **limits,
        )
    if action == "resumo":
        return transfer.check_summary(db, args.id)
    if action == "itens":
        return transfer.check_page(
            db, args.id, after=args.apos, limit=args.limite, result=args.resultado
        )
    if action == "listar":
        return {"conferencias": transfer.list_checks(db, args.execucao)}
    return export_transfer_check(db, args.id, args.tipo, args.saida)


def _execution_failed(action, result):
    """Código de saída 1 quando o lote deixou algo para o operador resolver."""
    if action in ("executar", "retomar"):
        return bool(result["problemas"] or result["tentativas_em_aberto"])
    if action == "reverter" and "confirmacao" in result and result.get("itens"):
        return any(
            item.get("estado") not in (None, "confirmada", "recuperada")
            for item in result["itens"]
        )
    if action == "recuperar":
        return any(item["estado"] == "intervencao" for item in result["itens"])
    return False


def _migration_report(args):
    from .planning import migration
    from .planning.migration_lab import prepare_lab

    if args.catalogo is not None or args.formato != "json":
        raise ValueError("O laboratório usa catálogo próprio e resposta em JSON.")
    if args.acao_migracao == "preparar":
        return prepare_lab(args.drive)
    if args.acao_migracao == "conferir-sincronizacao":
        return migration.confirm_sync(
            args.laboratorio,
            result=args.resultado,
            through=args.ate,
            operator=_operator(),
        )
    if args.acao_migracao == "executar":
        return migration.execute(
            args.laboratorio, args.id, args.operacoes, confirm=args.confirmar
        )
    if args.acao_migracao == "recuperar":
        return migration.recover(args.laboratorio)
    if args.acao_migracao == "reverter":
        return migration.reverse(
            args.laboratorio, args.execucoes.split(","), confirm=args.confirmar
        )
    return migration.journal(args.laboratorio, after=args.apos)


def main():
    args = _parser().parse_args()
    if sys.platform != "win32":
        print("O inventário requer Windows.", file=sys.stderr)
        return 1

    from .catalog import open_catalog
    from .inventory import check_scan_placement, import_map, resume_scan, start_scan
    from .reconciliation import compare_scans
    from .reports import inventory_report, write_report

    try:
        if args.comando == "laboratorio-migracao":
            sys.stdout.reconfigure(encoding="utf-8")
            result = _migration_report(args)
            write_report(result, sys.stdout, "json")
            if args.acao_migracao in ("executar", "reverter", "recuperar"):
                return int(
                    any(
                        item.get("estado")
                        in ("bloqueada", "intervencao", "nao_executada")
                        for item in result.get("itens", ())
                    )
                )
            return 0
        directory = (
            args.catalogo or Path(os.environ["LOCALAPPDATA"]) / "ReorganizatorPro"
        )
        if args.comando == "varrer":
            check_scan_placement(args.origem, directory)
        with open_catalog(directory) as db:
            if args.comando == "comparar":
                report = compare_scans(db, args.base, args.recente)
                write_report(report, sys.stdout, args.formato)
                return 0
            if args.comando in ("classificar", "revisar", "sugestoes", "duplicidades"):
                sys.stdout.reconfigure(encoding="utf-8")
                write_report(_classification_report(db, args), sys.stdout, args.formato)
                return 0
            if args.comando == "exclusoes":
                if args.formato != "json":
                    raise ValueError("Os comandos de exclusão respondem em JSON.")
                sys.stdout.reconfigure(encoding="utf-8")
                write_report(_deletions_report(db, args), sys.stdout, "json")
                return 0
            if args.comando == "raizes":
                sys.stdout.reconfigure(encoding="utf-8")
                write_report(_roots_report(db, args), sys.stdout, "json")
                return 0
            if args.comando == "execucao":
                if args.formato != "json":
                    raise ValueError("Os comandos de execução respondem em JSON.")
                sys.stdout.reconfigure(encoding="utf-8")
                result = _execution_report(db, args)
                write_report(result, sys.stdout, "json")
                return int(_execution_failed(args.acao_execucao, result))
            if args.comando == "conferencia":
                if args.formato != "json":
                    raise ValueError("Os comandos de conferência respondem em JSON.")
                sys.stdout.reconfigure(encoding="utf-8")
                result = _transfer_report(db, args)
                write_report(result, sys.stdout, "json")
                # Código 1 quando a conferência acusa problema ou fica incompleta.
                return int(
                    args.acao_conferencia in ("pastas", "varreduras", "lote")
                    and (result["problemas"] > 0 or result["conclusao"] != "completa")
                )
            if args.comando in PLANNING:
                if args.formato != "json":
                    raise ValueError("Os comandos de simulação respondem em JSON.")
                sys.stdout.reconfigure(encoding="utf-8")
                write_report(_planning_report(db, args), sys.stdout, "json")
                return 0
            if args.comando == "importar":
                run_id = import_map(db, args.mapa, encoding=args.codificacao)
            elif args.comando == "varrer":
                run_id = start_scan(db, args.origem)
                resume_scan(db, run_id)
            elif args.comando == "retomar":
                row = db.execute(
                    "SELECT id FROM scan_runs WHERE status = 'em_andamento'"
                ).fetchone()
                if row is None:
                    raise ValueError("Não há varredura pendente neste catálogo.")
                run_id = row["id"]
                resume_scan(db, run_id)
            else:
                run_id = args.id
            write_report(inventory_report(db, run_id), sys.stdout, args.formato)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    except FileExistsError:
        print("O arquivo de saída já existe e não foi substituído.", file=sys.stderr)
        return 1
    except OSError, sqlite3.Error, KeyError:
        print(
            "Falha no acesso à origem ou ao catálogo local protegido.", file=sys.stderr
        )
        return 1
    except KeyboardInterrupt:
        if args.comando == "laboratorio-migracao":
            message = "Operação interrompida. Use laboratorio-migracao recuperar."
        elif args.comando == "execucao":
            message = (
                "Lote interrompido. Use execucao recuperar e depois execucao retomar."
            )
        else:
            message = (
                "Operação interrompida. Use retomar se houver uma varredura pendente."
            )
        print(message, file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
