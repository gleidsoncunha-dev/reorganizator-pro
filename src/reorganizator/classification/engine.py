import re
from collections import defaultdict
from functools import lru_cache
from pathlib import PurePosixPath

from ..inventory import protection_reason
from ..windows import valid_component
from .config import contains, lookup
from .periods import (
    DESCRIPTOR_SEPARATOR,
    document_descriptors,
    find_period,
    suggested_name,
)

_PREFIX = re.compile(r"^\s*([0-9]+)\s+[-–]\s+")
_PROFILES = {
    "PJ": "01 - PESSOAS JURÍDICAS",
    "MEI": "01 - PESSOAS JURÍDICAS",
    "PF": "02 - PESSOAS FÍSICAS",
    "RURAL": "03 - PRODUTORES RURAIS",
    "DOMESTICO": "04 - EMPREGADORES DOMÉSTICOS",
    "AVULSO": "05 - CLIENTES AVULSOS",
}
_INSTALLMENT_LABEL = {
    "primeira": "PRIMEIRA PARCELA",
    "segunda": "SEGUNDA PARCELA",
    "encargos": "ENCARGOS",
}
_SUPPORTED = {"arquivo", "diretorio"}
_STATUS_LABELS = {"ativos": "ativo", "inativos": "inativo"}
_PROFILE_LABELS = {
    "pessoas juridicas": {"PJ", "MEI"},
    "pessoas fisicas": {"PF"},
    "produtores rurais": {"RURAL"},
    "empregadores domesticos": {"DOMESTICO"},
    "clientes avulsos": {"AVULSO"},
}
_EMPLOYEE_CONTEXT = {
    "pessoal",
    "departamento pessoal",
    "funcionarios",
    "funcionarios ativos",
    "funcionarios inativos",
}
_ORGANIZATIONAL_LABELS = {
    *_STATUS_LABELS,
    *_PROFILE_LABELS,
    *_EMPLOYEE_CONTEXT,
    "clientes",
    "fiscal",
    "contabil",
    "departamento fiscal",
    "departamento contabil",
    "cadastro e societario",
    "financeiro",
    "certidoes e regularidade",
    "certificados digitais",
    "contratos e procuracoes",
    "comunicacoes e protocolos",
    "consultoria e servicos avulsos",
    "historico",
    "gestao do escritorio",
    "acervo historico",
}


class Classifier:
    def __init__(self, revision, inventory_id):
        self.naming = revision.nomenclatura
        self.clients = {client.id: client for client in revision.cadastro.clientes}
        self.employees = {
            employee.id: employee for employee in revision.cadastro.funcionarios
        }
        self.customer_codes = {client.codigo for client in self.clients.values()}
        self.customer_names = defaultdict(set)
        for client in self.clients.values():
            self.customer_names[lookup(client.nome)].add(client.id)
        self.employee_names = defaultdict(set)
        self.employee_codes = defaultdict(set)
        for employee in self.employees.values():
            self.employee_names[employee.cliente, lookup(employee.nome)].add(
                employee.id
            )
            self.employee_codes[employee.cliente].add(employee.matricula)
        self.bindings = defaultdict(list)
        for binding in revision.cadastro.vinculos:
            if binding.inventario == inventory_id:
                self.bindings[binding.prefixo].append(binding)

        aliases = {
            lookup(key): lookup(value)
            for key, value in revision.aliases.aliases.items()
        }
        pattern = (
            re.compile(
                r"\b(?:"
                + "|".join(map(re.escape, sorted(aliases, key=len, reverse=True)))
                + r")\b"
            )
            if aliases
            else None
        )

        @lru_cache(maxsize=8192)
        def normalize(value):
            text = lookup(value)
            return (
                pattern.sub(lambda match: aliases[match.group()], text)
                if pattern
                else text
            )

        self.normalize = normalize
        self.categories = {
            category.id: category for category in revision.taxonomia.categorias
        }
        self.contexts = {
            category.id: tuple(map(normalize, category.contexto))
            for category in self.categories.values()
        }
        self.delimited_terms = {
            category.id: frozenset(map(normalize, category.termos_delimitados))
            for category in self.categories.values()
            if category.termos_delimitados
        }
        self.rules = defaultdict(list)
        for category in self.categories.values():
            for term in map(normalize, category.termos):
                self.rules[term.split()[0]].append((term, category.id))

        @lru_cache(maxsize=8192)
        def terms_at(segment):
            hits = {
                (term, category)
                for word in set(segment.split())
                for term, category in self.rules.get(word, ())
                if contains(segment, term)
            }
            return sorted(
                (term, category)
                for term, category in hits
                if not any(other != term and contains(other, term) for other, _ in hits)
            )

        self.terms_at = terms_at

    def normalize_folder(self, part):
        match = _PREFIX.match(part)
        if match:
            label = self.normalize(part[match.end() :])
            if label in _ORGANIZATIONAL_LABELS:
                return label
        return self.normalize(part)

    def identity(self, parts, prefixes, stem, *, file):
        bindings = [
            binding for path in prefixes for binding in self.bindings.get(path, ())
        ]
        if not bindings:
            return None, None, ["cliente_sem_vinculo"]
        client_ids = {binding.cliente for binding in bindings}
        if len(client_ids) != 1:
            return None, None, ["vinculos_de_cliente_conflitantes"]
        client = self.clients[next(iter(client_ids))]
        employees = {binding.funcionario for binding in bindings if binding.funcionario}
        employee = (
            self.employees[next(iter(employees))] if len(employees) == 1 else None
        )
        evidence = [
            {"vinculo": binding.prefixo, "evidencia": binding.evidencia}
            for binding in bindings
        ]
        if file and any(
            self.customer_names.get(lookup(part), set()) - {client.id}
            for part in DESCRIPTOR_SEPARATOR.split(stem)
        ):
            return None, None, [*evidence, "nome_oficial_diverge_do_vinculo"]
        if len(employees) > 1:
            return client, None, [*evidence, "vinculos_de_funcionario_conflitantes"]

        first_employee_depth = min(
            (
                (binding.prefixo.count("/") + 1 if binding.prefixo else 0)
                for binding in bindings
                if binding.funcionario
            ),
            default=len(parts) + 1,
        )
        bound_customer_prefixes = {
            binding.prefixo
            for binding in bindings
            if not binding.funcionario and binding.prefixo
        }
        for position, part in enumerate(parts, 1):
            match = _PREFIX.match(part)
            prefix = prefixes[position]
            is_folder = not file or position < len(parts)
            label = lookup(part[match.end() :] if match else part)
            if employee and position >= first_employee_depth:
                if is_folder:
                    if self.employee_names.get((client.id, label), set()) - {
                        employee.id
                    }:
                        return (
                            client,
                            None,
                            [*evidence, "nome_do_funcionario_diverge_do_vinculo"],
                        )
                    if (
                        match
                        and match[1] != employee.matricula
                        and (
                            position == first_employee_depth
                            or (
                                match[1] in self.employee_codes[client.id]
                                and label not in _ORGANIZATIONAL_LABELS
                                and not self.terms_at(self.normalize(label))
                            )
                        )
                    ):
                        return client, None, [*evidence, "matricula_diverge_do_vinculo"]
                continue
            # Vínculos expressos admitem nomes históricos, mas um nome oficial
            # divergente ou uma matrícula sob o empregador exige revisão.
            if is_folder and position < first_employee_depth:
                official = self.customer_names.get(label, set())
                if official - {client.id}:
                    return None, None, [*evidence, "nome_oficial_diverge_do_vinculo"]
                status = _STATUS_LABELS.get(label)
                profiles = _PROFILE_LABELS.get(label)
                if status and status != client.status:
                    evidence.append("status_do_ramo_diverge_do_cadastro")
                if profiles and client.tipo not in profiles:
                    evidence.append("perfil_do_ramo_diverge_do_cadastro")
                if (
                    prefix not in bound_customer_prefixes
                    and label in _ORGANIZATIONAL_LABELS
                ):
                    continue
            if not match:
                continue
            code = match[1]
            if (
                position > 1
                and self.normalize_folder(parts[position - 2]) in _EMPLOYEE_CONTEXT
                and prefix not in bound_customer_prefixes
                and not (position == len(parts) and file)
            ):
                return client, None, [*evidence, "matricula_sem_vinculo"]
            if code != client.codigo and (
                code in self.customer_codes or prefix in bound_customer_prefixes
            ):
                return None, None, [*evidence, "codigo_diverge_do_vinculo"]
        return client, employee, evidence

    def category(self, segments, raw_parts, client):
        raw = [self.terms_at(segment) for segment in segments]
        explanations = []
        selected = None
        from_file = False
        for position, matches in enumerate(raw):
            if not matches:
                continue
            eligible, unresolved = set(), set()
            for term, identifier in matches:
                category = self.categories[identifier]
                if term in self.delimited_terms.get(identifier, ()) and not any(
                    self.normalize(piece) == term
                    for piece in document_descriptors(raw_parts[position])
                ):
                    continue
                if category.perfis and client and client.tipo not in category.perfis:
                    continue
                if category.global_ and client and identifier == "acervo":
                    continue
                context = self.contexts[identifier]
                if context and not any(
                    segment == cue if index else contains(segment, cue)
                    for index, segment in enumerate(segments)
                    for cue in context
                ):
                    unresolved.add(identifier)
                    continue
                eligible.add(identifier)
                explanations.append(
                    {
                        "regra": identifier,
                        "termo": term,
                        "origem": "nome" if not position else "pasta",
                    }
                )
            if not eligible and unresolved:
                return (
                    None,
                    False,
                    [
                        *explanations,
                        {"regras_sem_contexto": sorted(unresolved)},
                        "categoria_sem_contexto",
                    ],
                )
            if not eligible:
                continue
            # Um sinal mais específico na mesma hierarquia tem precedência sobre seu ramo.
            winners = [
                identifier
                for identifier in sorted(eligible)
                if not any(self.is_parent(identifier, other) for other in eligible)
            ]
            if len(winners) != 1:
                return None, False, [*explanations, "regras_documentais_conflitantes"]
            candidate = winners[0]
            if selected is None or self.is_parent(selected, candidate):
                selected, from_file = candidate, position == 0
            elif candidate != selected and not self.is_parent(candidate, selected):
                return None, False, [*explanations, "nome_e_pasta_divergentes"]
        return self.categories.get(selected), from_file, explanations

    def is_parent(self, parent, child):
        first, second = self.categories[parent].destino, self.categories[child].destino
        return len(first) < len(second) and first == second[: len(first)]

    def classify(self, row):
        parts = row["path"].split("/")
        prefixes = ["", *("/".join(parts[:end]) for end in range(1, len(parts) + 1))]
        file = row["kind"] == "arquivo"
        suffix = PurePosixPath(row["name"]).suffix if file else ""
        stem = row["name"].removesuffix(suffix) if suffix else row["name"]
        parents = [
            "" if prefix in self.bindings else part
            for part, prefix in zip(parts[:-1], prefixes[1:-1])
        ]
        document_stem = "" if row["path"] in self.bindings and not file else stem
        normalizer = self.normalize if file else self.normalize_folder
        raw_parts = [document_stem, *reversed(parents)]
        segments = [
            normalizer(document_stem),
            *map(self.normalize_folder, reversed(parents)),
        ]
        client, employee, identity_evidence = self.identity(
            parts, prefixes, stem, file=file
        )
        category, name_match, category_evidence = self.category(
            segments, raw_parts, client
        )
        if row["kind"] not in _SUPPORTED or row["availability"] == "indisponivel":
            category, name_match = None, False
            category_evidence = ["tipo_ou_disponibilidade_exige_revisao"]
        period = find_period(
            document_stem,
            parents,
            segments,
            category.periodo if category else "opcional",
            include_leaf_month=not file,
        )
        own_markers = [
            marker
            for marker in self.naming.marcadores
            if contains(lookup(document_stem), lookup(marker))
        ]
        inherited_markers = [
            marker
            for marker in self.naming.marcadores
            if marker not in own_markers
            and any(contains(lookup(parent), lookup(marker)) for parent in parents)
        ]
        markers = [*own_markers, *inherited_markers]

        issues = list(period.issues)
        if inherited_markers:
            issues.append("marcador_herdado_exige_revisao")
        if not category:
            issues.append("categoria_nao_confirmada")
        if category and not category.global_ and not client:
            issues.append("cliente_obrigatorio")
        if category and category.global_ and client:
            issues.append("categoria_global_em_contexto_de_cliente")
        if employee and category and category.departamento != "pessoal":
            issues.append("departamento_diverge_de_funcionario")
        if any(
            isinstance(item, str) and item != "cliente_sem_vinculo"
            for item in identity_evidence
        ):
            issues.append("identidade_exige_revisao")
        if (
            category
            and category.global_
            and not client
            and identity_evidence == ["cliente_sem_vinculo"]
        ):
            identity_evidence = []

        target = None
        score = self.naming.arquivo if file and name_match else self.naming.pasta
        if not issues:
            target_parts = self.target(
                category,
                client,
                employee,
                row,
                stem,
                suffix,
                period,
                file and name_match,
                own_markers,
            )
            if all(
                valid_component(part)
                and len(part.encode("utf-16-le")) <= 510
                and not protection_reason(
                    part, directory=index < len(target_parts) - 1 or not file
                )
                for index, part in enumerate(target_parts)
            ):
                target = "/".join(target_parts)
            else:
                issues.append("destino_protegido_ou_invalido")
        if issues:
            score = min(
                score, self.naming.conferencia - 1 if self.naming.conferencia else 0
            )
        state = (
            "alta"
            if target and score >= self.naming.alta
            else "conferencia"
            if target and score >= self.naming.conferencia
            else "manual"
        )
        evidence = [*identity_evidence, *category_evidence, *dict.fromkeys(issues)]
        evidence.extend(
            {"marcador": marker, "origem": "pasta"} for marker in inherited_markers
        )
        if target and not file:
            evidence.append("destino_virtual_de_pasta")
        if target and file and not name_match:
            evidence.append("nome_original_preservado")
        return (
            category.id if category else None,
            client.id if client else None,
            employee.id if employee else None,
            category.departamento if category else None,
            period,
            markers,
            evidence,
            score,
            state,
            target,
        )

    def target(
        self,
        category,
        client,
        employee,
        row,
        stem,
        suffix,
        period,
        name_match,
        own_markers,
    ):
        path = []
        if client:
            path.extend(["01 - CLIENTES", _PROFILES[client.tipo]])
            if client.tipo in {"PJ", "MEI", "RURAL", "DOMESTICO"}:
                path.append("ATIVOS" if client.status == "ativo" else "INATIVOS")
            path.append(f"{client.codigo} - {client.nome}")
        path.extend(category.destino[:1])
        if employee:
            path.extend(["FUNCIONÁRIOS", f"{employee.matricula} - {employee.nome}"])
        path.extend(category.destino[1:])
        if period.year is not None:
            path.append(str(period.year))
        if period.competence:
            path.append(period.competence)
        if period.installment:
            path.append(_INSTALLMENT_LABEL[period.installment])
        if row["kind"] == "arquivo":
            path.append(
                suggested_name(row["name"], stem, suffix, period, file_match=name_match)
            )
        elif own_markers:
            path.append(row["name"])
        return path
