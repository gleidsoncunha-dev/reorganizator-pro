import csv

import pytest
from test_classification import _command
from test_interface import StubDialogs, _idle, _prepared, _window
from test_simulation import _snapshot

from reorganizator import browse
from reorganizator.catalog import open_catalog
from reorganizator.classification import review
from reorganizator.exports import export_plan
from reorganizator.planning import simulation

PAGO = "00041 - ALFA/FISCAL/01-2026 - DAS - PAGO.PDF"
FEB = "00041 - ALFA/FISCAL/02-2026 - DAS.pdf"
MAR = "00041 - ALFA/FISCAL/03-2026 - DAS.pdf"
BETA = "00042 - BETA/FISCAL/04-2026 - DAS.pdf"


def _items(db, classification_id, **filters):
    rows = browse.suggestions(db, classification_id, **filters)["itens"]
    return {row["origem"]: row for row in rows}


def test_reviews_are_appended_and_change_the_effective_proposal(tmp_path):
    source, _, classification_id, _ = _prepared(tmp_path)
    before = _snapshot(source)
    with open_catalog(tmp_path / "catalogo") as db:
        rows = _items(db, classification_id)
        original = rows[PAGO]
        assert original["revisao"] == "pendente"

        result = review.review(
            db, classification_id, [PAGO, FEB], "aceitar", operator="analista"
        )
        assert result["registradas"] == 2
        # Repetir a mesma decisão não duplica o registro.
        again = review.review(
            db, classification_id, [PAGO], "aceitar", operator="analista"
        )
        assert again["registradas"] == 0

        review.review(
            db,
            classification_id,
            [MAR],
            "corrigir",
            operator="analista",
            target="REVISAO\\2026-03 - DAS.pdf",
        )
        review.review(db, classification_id, [BETA], "rejeitar", operator="analista")
        review.review(
            db,
            classification_id,
            [MAR],
            "propor_regra",
            operator="analista",
            note="Guias de março sem competência explícita.",
        )

        rows = _items(db, classification_id)
        assert rows[MAR]["destino"] == "REVISAO/2026-03 - DAS.pdf"
        assert rows[MAR]["destino_regra"] != rows[MAR]["destino"]
        assert rows[MAR]["revisao"] == "corrigida"
        assert rows[MAR]["categoria"] == rows[MAR]["categoria_regra"]
        assert rows[BETA]["revisao"] == "rejeitada"
        assert set(_items(db, classification_id, review="aceita")) == {PAGO, FEB}
        assert set(_items(db, classification_id, review="corrigida")) == {MAR}

        history = review.history(db, classification_id, MAR)
        assert [entry["acao"] for entry in history] == ["propor_regra", "corrigir"]
        assert history[0]["observacao"].startswith("Guias de março")
        assert history[1]["operador"] == "analista"

        board = browse.dashboard(db, 1, classification_id)
        assert board["classificacao"]["revisoes"] == {
            "aceita": 2,
            "rejeitada": 1,
            "corrigida": 1,
            "propostas_de_regra": 1,
        }

        # A proposta das regras continua intacta no catálogo.
        stored = db.execute(
            "SELECT target FROM suggestions WHERE classification_id = ? AND path = ?",
            (classification_id, MAR),
        ).fetchone()[0]
        assert stored == rows[MAR]["destino_regra"]

        # Nova decisão vale sobre a anterior; a correção continua como destino.
        review.review(db, classification_id, [MAR], "rejeitar", operator="analista")
        review.review(db, classification_id, [MAR], "aceitar", operator="analista")
        row = _items(db, classification_id)[MAR]
        assert (row["revisao"], row["destino"]) == (
            "aceita",
            "REVISAO/2026-03 - DAS.pdf",
        )
    assert _snapshot(source) == before


def test_corrections_are_validated_like_the_simulation(tmp_path):
    _, _, classification_id, _ = _prepared(tmp_path)
    with open_catalog(tmp_path / "catalogo") as db:
        category = db.execute(
            "SELECT id, department FROM categories ORDER BY id LIMIT 1"
        ).fetchone()
        cases = [
            ({"target": "FISCAL/CON.pdf"}, "nome_reservado_windows"),
            ({"target": "../fora.pdf"}, "travessia_fora_da_raiz"),
            ({"target": "C:\\fora.pdf"}, "caminho_absoluto_ou_dispositivo"),
            ({"target": "Senhas/arquivo.pdf"}, "exclus"),
            ({"category": "nao.existe"}, "Categoria inexistente"),
            ({}, "não altera"),
        ]
        for changes, message in cases:
            with pytest.raises(ValueError, match=message):
                review.review(
                    db, classification_id, [PAGO], "corrigir", operator="x", **changes
                )
        with pytest.raises(ValueError, match="uma proposta por vez"):
            review.review(
                db,
                classification_id,
                [PAGO, FEB],
                "corrigir",
                operator="x",
                target="a.pdf",
            )
        with pytest.raises(ValueError, match="500 caracteres"):
            review.review(db, classification_id, [PAGO], "propor_regra", operator="x")
        with pytest.raises(ValueError, match="não pertencem"):
            review.review(
                db, classification_id, ["inexistente"], "aceitar", operator="x"
            )
        with pytest.raises(ValueError, match="só mudam em uma correção"):
            review.review(
                db, classification_id, [PAGO], "aceitar", operator="x", target="a.pdf"
            )

        review.review(
            db,
            classification_id,
            [PAGO],
            "corrigir",
            operator="x",
            category=category["id"],
        )
        row = _items(db, classification_id)[PAGO]
        assert row["categoria"] == category["id"]
        assert row["departamento"] == category["department"]
        assert row["destino"] == row["destino_regra"]
        assert db.execute("SELECT count(*) FROM suggestion_reviews").fetchone()[0] == 1


def test_new_plans_use_reviewed_proposals_and_old_plans_warn(tmp_path):
    _, run_id, classification_id, old_plan = _prepared(tmp_path)
    with open_catalog(tmp_path / "catalogo") as db:
        assert simulation.plan_summary(db, old_plan)["revisoes_posteriores"] == 0
        review.review(db, classification_id, [BETA], "rejeitar", operator="x")
        review.review(
            db,
            classification_id,
            [MAR],
            "corrigir",
            operator="x",
            target="REVISAO/m.pdf",
        )
        # Uma proposta manual com destino entra no plano depois de aceita.
        candidates = [
            row
            for row in browse.suggestions(db, classification_id, state="manual")[
                "itens"
            ]
            if row["destino"] and row["tipo"] == "arquivo"
        ]
        manual = candidates[0] if candidates else None
        if manual is not None:
            review.review(
                db, classification_id, [manual["origem"]], "aceitar", operator="x"
            )
        review.review(
            db, classification_id, [PAGO], "propor_regra", operator="x", note="nota"
        )
        assert simulation.plan_summary(db, old_plan)["revisoes_posteriores"] == (
            3 if manual else 2
        )

        plan = simulation.create_plan(db, classification_id)
        assert plan["revisoes_posteriores"] == 0
        rows = {
            row["origem"]: row
            for row in browse.operations(db, plan["plano_id"])["itens"]
        }
        assert BETA not in rows
        assert rows[MAR]["destino_proposto"] == "REVISAO/m.pdf"
        assert rows[MAR]["revisao_proposta"] == "corrigida"
        assert rows[PAGO]["revisao_proposta"] == "pendente"
        if manual is not None:
            assert manual["origem"] in rows

        exported = export_plan(db, plan["plano_id"], "csv")
    with open(exported["arquivo"], encoding="utf-8-sig", newline="") as source:
        records = list(csv.DictReader(source))
    by_source = {record["origem"]: record for record in records}
    assert by_source[MAR]["revisao_proposta"] == "corrigida"
    assert run_id == 1


def test_cli_review_command(tmp_path):
    _, _, classification_id, _ = _prepared(tmp_path)
    result = _command(
        tmp_path,
        "revisar",
        classification_id,
        "--acao",
        "aceitar",
        "--caminho",
        PAGO,
        "--caminho",
        FEB,
    )
    assert result["registradas"] == 2
    corrected = _command(
        tmp_path,
        "revisar",
        classification_id,
        "--acao",
        "corrigir",
        "--caminho",
        MAR,
        "--destino",
        "REVISAO/m.pdf",
    )
    assert corrected["registradas"] == 1
    error = _command(
        tmp_path,
        "revisar",
        classification_id,
        "--acao",
        "corrigir",
        "--caminho",
        MAR,
        "--destino",
        "CON.pdf",
        success=False,
    )
    assert "nome_reservado_windows" in error
    page = _command(tmp_path, "sugestoes", classification_id, "--limite", 500)
    assert {item["origem"] for item in page["itens"]} >= {PAGO, FEB, MAR}


def test_interface_reviews_proposals_and_warns_about_the_plan(qtbot, tmp_path):
    source, _, classification_id, _ = _prepared(tmp_path)
    before = _snapshot(source)

    class Dialogs(StubDialogs):
        def correction(self, categories, category, target):
            self.categories = categories
            return category, "REVISAO/corrigido.pdf"

        def note(self, title, prompt):
            return "Sugestão de regra fictícia"

    dialogs = Dialogs()
    window = _window(qtbot, tmp_path, dialogs)
    page = window.classification_page
    table = page.model
    qtbot.waitUntil(lambda: window.context.plan is not None, timeout=10000)
    qtbot.waitUntil(lambda: table.complete and table.rowCount() > 0, timeout=10000)

    def select(path):
        row = next(i for i, item in enumerate(table.rows()) if item["origem"] == path)
        page.view.clearSelection()
        page.view.selectRow(row)

    def wait_review(path, state):
        qtbot.waitUntil(
            lambda: (
                table.complete
                and any(
                    item["origem"] == path and item["revisao"] == state
                    for item in table.rows()
                )
            ),
            timeout=10000,
        )

    select(PAGO)
    page.accept_selected()
    _idle(qtbot, window)
    wait_review(PAGO, "aceita")

    select(MAR)
    page.correct()
    _idle(qtbot, window)
    wait_review(MAR, "corrigida")
    assert dialogs.categories
    row = next(item for item in table.rows() if item["origem"] == MAR)
    assert row["destino"] == "REVISAO/corrigido.pdf"
    assert page.model.columns[-1].display(row).endswith("(corrigido)")

    select(BETA)
    page.reject_selected()
    _idle(qtbot, window)
    wait_review(BETA, "rejeitada")

    select(FEB)
    page.propose_rule()
    _idle(qtbot, window)
    select(FEB)
    qtbot.waitUntil(
        lambda: "Sugestão de regra fictícia" in page.history.toPlainText(),
        timeout=10000,
    )

    # O plano anterior avisa que há revisões posteriores.
    qtbot.waitUntil(
        lambda: "Simule novamente" in window.operations.summary.text(), timeout=10000
    )
    window.simulate()
    _idle(qtbot, window)
    operations = window.operations.model
    qtbot.waitUntil(
        lambda: (
            window.context.plan == 2
            and operations.complete
            and operations.rowCount() > 0
        ),
        timeout=10000,
    )
    rows = {item["origem"]: item for item in operations.rows()}
    assert BETA not in rows
    assert rows[MAR]["destino"] == "REVISAO/corrigido.pdf"
    assert "Simule novamente" not in window.operations.summary.text()
    assert not dialogs.errors, dialogs.errors
    assert _snapshot(source) == before
    with open_catalog(tmp_path / "catalogo") as db:
        actions = [
            row[0]
            for row in db.execute("SELECT action FROM suggestion_reviews ORDER BY id")
        ]
    assert actions == ["aceitar", "corrigir", "rejeitar", "propor_regra"]
    assert classification_id == 1
