"""Rótulos e formatação em português do Brasil para a interface."""

from datetime import datetime

UNKNOWN = "—"

LABELS = {
    # Estados de proposta
    "alta": "Alta",
    "conferencia": "Conferência",
    "manual": "Manual",
    # Situação e decisão das operações
    "liberada": "Liberada",
    "bloqueada": "Bloqueada",
    "pendente": "Pendente",
    "aprovada": "Aprovada",
    "rejeitada": "Rejeitada",
    "revalidacao_pendente": "Revalidação pendente",
    # Inventário
    "em_andamento": "Em andamento",
    "completo": "Completo",
    "parcial": "Parcial",
    "mapa_txt": "Mapa TXT",
    "varredura": "Varredura",
    "disco": "Disco (metadados)",
    "somente_catalogo": "Somente catálogo",
    # Tipos de item
    "arquivo": "Arquivo",
    "diretorio": "Pasta",
    "referencia_nativa": "Referência nativa",
    "atalho": "Atalho",
    "link_simbolico": "Link simbólico",
    "juncao": "Junção",
    "ponto_reanalise": "Ponto de nova análise",
    # Disponibilidade
    "somente_mapa": "Somente no mapa",
    "disponivel_local": "Disponível localmente",
    "indisponivel": "Indisponível",
    "desconhecida": "Desconhecida",
    # Revisões
    "aprovar": "Aprovação",
    "rejeitar": "Rejeição",
    "ajustar": "Ajuste de destino",
    "aceitar": "Aceite",
    "corrigir": "Correção",
    "propor_regra": "Proposta de regra",
    # Estados de revisão de proposta
    "aceita": "Aceita",
    "corrigida": "Corrigida",
    # Duplicidades
    "exata": "Duplicidade exata (hash)",
    "homonimos_divergentes": "Homônimos com conteúdo divergente",
    "nomes_semelhantes": "Nomes semelhantes",
    "versoes": "Famílias de versões",
    "pastas_possiveis": "Possíveis pastas duplicadas",
    "residuos": "Resíduos",
    # Perfil do volume e execução por raiz
    "ntfs_local": "NTFS local",
    "drive_espelho": "Espelho do Google Drive",
    "drive_streaming": "Streaming do Google Drive",
    "somente_leitura": "Somente leitura",
    "nao_autorizada": "Não autorizada",
    "autorizada": "Autorizada",
    "revogada": "Revogada",
    "invalidada": "Autorização invalidada",
    "backup_independente": "Backup independente",
    "lixeira_drive": "Lixeira do Google Drive",
    "outro": "Outra forma",
    # Execução: tipos, estados do lote, dos itens e do journal
    "criar_pasta": "Criar pasta",
    "mover_arquivo": "Mover arquivo",
    "mover_pasta": "Mover pasta",
    "transferir_arquivo": "Transferir arquivo",
    "excluir_arquivo": "Excluir arquivo",
    "excluir_pasta_vazia": "Excluir pasta vazia",
    "pausada": "Pausada",
    "concluida": "Concluída",
    "cancelada": "Cancelada",
    "ja_existia": "Já existia",
    "falhou": "Falhou",
    "confirmada": "Confirmada",
    "recuperada": "Recuperada",
    "nao_executada": "Não executada",
    "intervencao": "Intervenção pendente",
    "nao_se_aplica": "Não se aplica",
    "divergente": "Divergente",
    "executar": "Execução",
    "reverter": "Reversão",
    # Motivos de exclusão
    "copia_exata": "Cópia exata",
    "residuo": "Resíduo",
    "origem_ja_transferida": "Origem já transferida",
    "pasta_vazia": "Pasta vazia",
    "decisao_operador": "Decisão do operador",
    # Conferência de transferência
    "pastas": "Entre pastas",
    "lote": "Por lote",
    "completa": "Completa",
    "incompleta": "Incompleta",
    "presente_igual": "Presente igual",
    "presente_diferente": "Presente com conteúdo diferente",
    "ausente_no_destino": "Ausente no destino",
    "so_no_destino": "Só no destino",
    "ficou_para_tras": "Ficou para trás",
    "origem_ainda_presente": "Origem ainda presente",
    "na_lixeira": "Na Lixeira",
    "nao_conferido": "Não conferido",
}

# Riscos da prévia do lote e da reversão.
RISKS = {
    "atravessa_sincronizacao": "movimentos que entram ou saem do espelho do Drive",
    "exclusao_no_espelho": (
        "exclusões no espelho, que também vão para a lixeira do Drive"
    ),
    "restauracao_pela_lixeira_do_windows": (
        "restauração pela Lixeira do Windows, que pode criar um arquivo novo na "
        "nuvem. Prefira a lixeira do Drive"
    ),
}

PROFILE_REASONS = {
    "ntfs_local": "Volume NTFS local fixo",
    "espelho_meu_drive": "Meu Drive espelhado, pela configuração do cliente",
    "pasta_sincronizada_pelo_drive": "Pasta do computador sincronizada pelo Drive",
    "declarada_pelo_operador": "Sincronização declarada pelo operador",
    "drive_streaming": "Unidade virtual do Drive em streaming",
    "unidade_de_rede": "Unidade de rede",
    "unidade_removivel": "Unidade removível",
    "tipo_de_unidade_sem_suporte": "Tipo de unidade sem suporte",
    "sistema_de_arquivos_sem_identidade": "Sistema de arquivos sem identidade de arquivo",
    "volume_sem_nome": "Unidade sem volume próprio, como SUBST",
}

ROOT_PROBLEMS = {
    "perfil_drive_streaming": "streaming do Drive só permite leitura",
    "perfil_somente_leitura": "o volume só permite leitura",
    "contem_pasta_sincronizada": (
        "a pasta contém uma pasta sincronizada pelo Drive. Escolha o espelho ou "
        "uma pasta fora dele"
    ),
    "sincronizacao_a_declarar": (
        "há pastas temporárias do Drive acima dela. Informe se é sincronizada"
    ),
}

REASONS = {
    "origem_nao_verificavel": "Origem não verificável (plano de mapa)",
    "origem_alterada": "Origem alterada",
    "origem_ausente": "Origem ausente",
    "identidade_nao_confirmada": "Identidade não confirmada",
    "acesso_desconhecido": "Acesso incerto",
    "politica_de_exclusao": "Política de exclusões",
    "movimento_encadeado": "Movimento encadeado",
    "raiz_de_destino_insegura": "Raiz de destino insegura",
    "raiz_de_destino_indisponivel": "Raiz de destino indisponível",
    "caminho_longo": "Caminho longo",
    "mudanca_apenas_de_caixa": "Mudança apenas de caixa",
    "destino_dentro_da_origem": "Destino dentro da origem",
    "destinos_sobrepostos": "Destinos sobrepostos",
    "colisao_normalizada": "Colisão normalizada",
    "ancestral_e_arquivo": "Ancestral é arquivo",
    "ponto_reanalise_no_caminho": "Ponto de nova análise no caminho",
    "destino_existente": "Destino existente",
    "nome_reservado_windows": "Nome reservado do Windows",
    "fluxo_alternativo_ntfs": "Fluxo alternativo do NTFS",
    "caractere_invalido": "Caractere inválido",
    "travessia_fora_da_raiz": "Travessia fora da raiz",
    "caminho_absoluto_ou_dispositivo": "Caminho absoluto, de dispositivo ou UNC",
    "segmento_longo": "Segmento longo",
    "componente_vazio": "Componente vazio",
    # Recusas do executor
    "arquivo_em_uso": "Arquivo aberto por outro programa",
    "pasta_em_uso": "Pasta com arquivo aberto",
    "destino_ocupado": "Destino ocupado",
    "dependencia_falhou": "Dependência falhou",
    "raiz_sem_autorizacao": "Raiz sem autorização de execução",
    "pasta_nao_vazia": "Pasta não está vazia",
    "subarvore_alterada": "Conteúdo da pasta mudou",
    "maior_que_a_lixeira": "Maior que a Lixeira",
    "lixeira_recusou": "Lixeira recusou",
    "lixeira_esvaziada": "Saiu da Lixeira",
    "copia_divergente": "Cópia não confere",
    "acesso_negado": "Acesso negado",
    "acesso_incerto": "Acesso incerto",
    "espaco_insuficiente_no_destino": "Espaço insuficiente no destino",
    "pasta_entre_volumes": "Pasta entre volumes",
}


def label(value):
    if value is None:
        return UNKNOWN
    return LABELS.get(value, str(value))


def reason(value):
    return REASONS.get(value, str(value).replace("_", " ").capitalize())


def integer(value):
    if value is None:
        return UNKNOWN
    return f"{value:,}".replace(",", ".")


def size(value):
    if value is None:
        return UNKNOWN
    units = ("B", "KB", "MB", "GB", "TB")
    amount = float(value)
    for unit in units:
        if amount < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(amount)} B"
            return f"{amount:.1f} {unit}".replace(".", ",")
        amount /= 1024
    return UNKNOWN


def local_time(value):
    """Data UTC do catálogo exibida no fuso local."""
    if not value:
        return UNKNOWN
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return value
    return moment.astimezone().strftime("%d/%m/%Y %H:%M")


def value(item):
    if item is None:
        return UNKNOWN
    if isinstance(item, bool):
        return "Sim" if item else "Não"
    if isinstance(item, (list, tuple)):
        return ", ".join(map(str, item)) if item else UNKNOWN
    return str(item)


def reasons(entries):
    if not entries:
        return ""
    return "; ".join(
        reason(entry["motivo"])
        + (
            f" (op. {entry['operacao_relacionada']})"
            if "operacao_relacionada" in entry
            else ""
        )
        for entry in entries
    )


def evidence(item):
    """Justificativa legível. Algumas evidências trazem campos estruturados."""
    if isinstance(item, dict):
        if set(item) == {"marcador", "origem"}:
            return f"marcador {item['marcador']} presente na {item['origem']}"
        return ", ".join(f"{key}: {value}" for key, value in item.items())
    return str(item).replace("_", " ")
