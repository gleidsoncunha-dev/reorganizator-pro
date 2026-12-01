import re
import unicodedata
from hashlib import sha256
from importlib.resources import files
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..inventory import protection_reason
from ..windows import readable_map, valid_component

_MAX_YAML_BYTES = 2 * 1024 * 1024
Profile = Literal["PJ", "MEI", "PF", "RURAL", "DOMESTICO", "AVULSO"]
Identifier = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,79}$")]
Label = Annotated[str, Field(min_length=1, max_length=180)]
Code = Annotated[str, Field(pattern=r"^[0-9]{1,32}$")]
Score = Annotated[int, Field(ge=0, le=100)]


def lookup(value):
    normalized = unicodedata.normalize("NFKD", value.casefold())
    plain = "".join(char for char in normalized if not unicodedata.combining(char))
    return " ".join(re.findall(r"[^\W_]+", plain))


def contains(text, phrase):
    return bool(phrase) and f" {phrase} " in f" {text} "


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Category(Model):
    id: Identifier
    destino: Annotated[list[Label], Field(min_length=1, max_length=8)]
    departamento: Identifier
    termos: list[Label] = Field(default_factory=list)
    termos_delimitados: list[Label] = Field(default_factory=list)
    contexto: list[Label] = Field(default_factory=list)
    perfis: list[Profile] = Field(default_factory=list)
    periodo: Literal["mensal", "anual", "decimo", "opcional"] = "opcional"
    global_: bool = Field(default=False, alias="global")


class Taxonomy(Model):
    categorias: Annotated[list[Category], Field(min_length=1)]

    @model_validator(mode="after")
    def validate_categories(self):
        if len({category.id for category in self.categorias}) != len(self.categorias):
            raise ValueError("IDs de categorias duplicados")
        for category in self.categorias:
            if not all(valid_component(part) for part in category.destino):
                raise ValueError("Segmento de categoria inválido")
            if any(
                not lookup(term)
                for term in category.termos
                + category.contexto
                + category.termos_delimitados
            ):
                raise ValueError("Termo sem caracteres pesquisáveis")
            if set(category.termos_delimitados) - set(category.termos):
                raise ValueError("Termo delimitado ausente da lista de termos")
        return self


class Aliases(Model):
    aliases: dict[Label, Label]

    @model_validator(mode="after")
    def validate_aliases(self):
        normalized = {lookup(key): lookup(value) for key, value in self.aliases.items()}
        if len(normalized) != len(self.aliases) or any(
            not key or not value or value in normalized
            for key, value in normalized.items()
        ):
            raise ValueError("Aliases duplicados, vazios ou encadeados")
        return self


class Naming(Model):
    arquivo: Score
    pasta: Score
    alta: Score
    conferencia: Score
    marcadores: list[Label]
    residuos: list[Label]

    @model_validator(mode="after")
    def validate_scores(self):
        if (
            not self.pasta < self.alta <= self.arquivo
            or not self.conferencia < self.alta
        ):
            raise ValueError("Limites de confiança inconsistentes")
        return self


class Client(Model):
    id: Identifier
    codigo: Code
    tipo: Profile
    nome: Label
    status: Literal["ativo", "inativo"]


class Employee(Model):
    id: Identifier
    cliente: Identifier
    matricula: Code
    nome: Label


class Binding(Model):
    inventario: Annotated[int, Field(gt=0)]
    prefixo: Annotated[str, Field(max_length=32767)]
    cliente: Identifier
    funcionario: Identifier | None = None
    evidencia: Label


class Register(Model):
    clientes: list[Client] = Field(default_factory=list)
    funcionarios: list[Employee] = Field(default_factory=list)
    vinculos: list[Binding] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_register(self):
        clients = {item.id: item for item in self.clientes}
        employees = {item.id: item for item in self.funcionarios}
        if len(clients) != len(self.clientes) or len(employees) != len(
            self.funcionarios
        ):
            raise ValueError("IDs de cadastro duplicados")
        for entry in [*self.clientes, *self.funcionarios]:
            if not valid_component(entry.nome):
                raise ValueError("Nome de cadastro inválido")
        for employee in self.funcionarios:
            if employee.cliente not in clients:
                raise ValueError("Funcionário sem empregador cadastrado")
        for binding in self.vinculos:
            if binding.prefixo and not all(
                valid_component(part) and not protection_reason(part, directory=True)
                for part in binding.prefixo.split("/")
            ):
                raise ValueError(
                    "Prefixo deve ser um caminho relativo separado por barras"
                )
            if binding.cliente not in clients or (
                binding.funcionario
                and (
                    binding.funcionario not in employees
                    or employees[binding.funcionario].cliente != binding.cliente
                )
            ):
                raise ValueError("Vínculo sem cadastro correspondente")
        if len(
            {(b.inventario, b.prefixo, b.cliente, b.funcionario) for b in self.vinculos}
        ) != len(self.vinculos):
            raise ValueError("Vínculo duplicado")
        return self


class Revision(Model):
    motor: int = 1
    taxonomia: Taxonomy
    aliases: Aliases
    nomenclatura: Naming
    cadastro: Register

    def snapshot(self):
        payload = self.model_dump_json(by_alias=True)
        return sha256(payload.encode("utf-8")).hexdigest(), payload


class _UniqueSafeLoader(yaml.SafeLoader):
    def compose_node(self, parent, index):
        event = self.peek_event()
        if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None):
            raise yaml.YAMLError("Âncoras e referências não são aceitas")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or key in result:
                raise yaml.YAMLError("Chave inválida ou duplicada")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def _document(filename, model, directory=None, *, path=None):
    try:
        if path is None and directory is None:
            resource = files("reorganizator").joinpath("config", filename)
            with resource.open("rb") as source:
                data = source.read(_MAX_YAML_BYTES + 1)
        else:
            with (
                readable_map(
                    path if path is not None else directory / filename
                ) as local,
                local.open("rb") as source,
            ):
                data = source.read(_MAX_YAML_BYTES + 1)
        if len(data) > _MAX_YAML_BYTES:
            raise ValueError("Arquivo acima do limite")
        return model.model_validate(
            yaml.load(data.decode("utf-8-sig"), Loader=_UniqueSafeLoader)
        )
    except OSError, ValueError, yaml.YAMLError, ValidationError, RecursionError:
        raise ValueError(
            f"YAML inválido ou indisponível em {filename}. Confira o formato e os campos."
        ) from None


def load_revision(*, directory=None, register_path=None):
    return Revision(
        taxonomia=_document("classification.yaml", Taxonomy, directory),
        aliases=_document("aliases.yaml", Aliases, directory),
        nomenclatura=_document("naming_rules.yaml", Naming, directory),
        cadastro=_document("cadastro.yaml", Register, path=register_path)
        if register_path is not None
        else Register(),
    )
