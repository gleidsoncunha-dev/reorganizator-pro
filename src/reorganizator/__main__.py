import argparse
import os
import sqlite3
import sys
from pathlib import Path

from . import __version__


def _parser():
    parser = argparse.ArgumentParser(
        description="Reorganizator Pro — inventário e classificação somente leitura"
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
    return parser


def _classification_report(db, args):
    if args.formato != "json":
        raise ValueError("Os comandos de classificação e duplicidades usam JSON.")
    if args.comando == "classificar":
        from .classification.config import load_revision
        from .classification.service import classify_inventory

        revision = load_revision(directory=args.regras, register_path=args.cadastro)
        return classify_inventory(db, args.id, revision)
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


def main():
    args = _parser().parse_args()
    if sys.platform != "win32":
        print("O inventário requer Windows.", file=sys.stderr)
        return 1

    from .catalog import open_catalog
    from .inventory import check_scan_placement, import_map, resume_scan, start_scan
    from .reports import inventory_report, write_report

    try:
        directory = (
            args.catalogo or Path(os.environ["LOCALAPPDATA"]) / "ReorganizatorPro"
        )
        if args.comando == "varrer":
            check_scan_placement(args.origem, directory)
        with open_catalog(directory) as db:
            if args.comando in ("classificar", "sugestoes", "duplicidades"):
                sys.stdout.reconfigure(encoding="utf-8")
                write_report(_classification_report(db, args), sys.stdout, args.formato)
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
    except OSError, sqlite3.Error, KeyError:
        print(
            "Falha no acesso à origem ou ao catálogo local protegido.", file=sys.stderr
        )
        return 1
    except KeyboardInterrupt:
        print(
            "Operação interrompida. Use retomar se houver uma varredura pendente.",
            file=sys.stderr,
        )
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
