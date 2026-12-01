import os

# A interface roda sem janela visível nos testes.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
