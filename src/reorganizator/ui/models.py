"""Modelos Qt que buscam páginas do catálogo em segundo plano."""

from dataclasses import dataclass, field

from PySide6.QtCore import (
    QAbstractItemModel,
    QAbstractTableModel,
    QModelIndex,
    Qt,
    Signal,
)

from . import text

PAGE = 200


def _valid(index):
    return index is not None and index.isValid()


@dataclass(frozen=True)
class Column:
    key: str
    header: str
    format: object = None
    numeric: bool = False
    width: int = 0  # Largura inicial em múltiplos da altura da fonte; 0 = padrão.

    def display(self, row):
        value = row.get(self.key)
        if self.format is not None:
            return self.format(value, row)
        return text.value(value)


class PagedTableModel(QAbstractTableModel):
    """Tabela paginada por cursor. Cada página chega pela conexão de leitura."""

    loading_changed = Signal(bool)
    failed = Signal(str)
    page_loaded = Signal(int)

    def __init__(self, catalog, columns, parent=None):
        super().__init__(parent)
        self.catalog = catalog
        self.columns = list(columns)
        self._rows = []
        self._query = None
        self._first = None
        self._cursor = None
        self._complete = True
        self._loading = False
        self._generation = 0

    def set_catalog(self, catalog):
        self.catalog = catalog
        self.clear()

    def set_query(self, fn, first_cursor, **kwargs):
        """Define a consulta ``fn(db, ..., after=cursor, limit=n)`` e carrega a 1ª página."""
        self.beginResetModel()
        self._generation += 1
        self._rows = []
        self._query = (fn, kwargs)
        self._first = first_cursor
        self._cursor = first_cursor
        self._complete = False
        self._set_loading(False)
        self.endResetModel()
        self._request()

    def clear(self):
        self.beginResetModel()
        self._generation += 1
        self._rows = []
        self._query = None
        self._complete = True
        self._set_loading(False)
        self.endResetModel()

    def reload(self):
        if self._query is not None:
            fn, kwargs = self._query
            self.set_query(fn, self._first, **kwargs)

    def _set_loading(self, value):
        if self._loading != value:
            self._loading = value
            self.loading_changed.emit(value)

    @property
    def loading(self):
        return self._loading

    @property
    def complete(self):
        return self._complete

    def row(self, index):
        return self._rows[index]

    def rows(self):
        return list(self._rows)

    def _request(self):
        if self._query is None or self._complete or self._loading:
            return
        if self.catalog is None:
            return
        fn, kwargs = self._query
        generation = self._generation
        self._set_loading(True)
        self.catalog.read(
            fn,
            **kwargs,
            after=self._cursor,
            limit=PAGE,
            on_result=lambda page: self._loaded(generation, page),
            on_error=lambda message: self._error(generation, message),
        )

    def _loaded(self, generation, page):
        if generation != self._generation:
            return
        items = page["itens"]
        if items:
            start = len(self._rows)
            self.beginInsertRows(QModelIndex(), start, start + len(items) - 1)
            self._rows.extend(items)
            self.endInsertRows()
        self._cursor = page["proximo_cursor"]
        self._complete = self._cursor is None
        self._set_loading(False)
        self.page_loaded.emit(len(self._rows))

    def _error(self, generation, message):
        if generation != self._generation:
            return
        self._complete = True
        self._set_loading(False)
        self.failed.emit(message)

    # API do modelo
    def rowCount(self, parent=None):
        return 0 if _valid(parent) else len(self._rows)

    def columnCount(self, parent=None):
        return 0 if _valid(parent) else len(self.columns)

    def canFetchMore(self, parent=None):
        return not _valid(parent) and not self._complete and not self._loading

    def fetchMore(self, parent=None):
        if not _valid(parent):
            self._request()

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        column = self.columns[index.column()]
        row = self._rows[index.row()]
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            return column.display(row)
        if role == Qt.TextAlignmentRole and column.numeric:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.AccessibleTextRole:
            return f"{column.header}: {column.display(row)}"
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.columns[section].header
        return None


@dataclass(eq=False)
class Node:
    data: dict
    folder: bool
    parent: Node | None = None
    row: int = 0
    children: list = field(default_factory=list)
    cursor: object = None
    complete: bool = False
    loading: bool = False


class LazyTreeModel(QAbstractItemModel):
    """Árvore com expansão sob demanda e filhos carregados em páginas."""

    failed = Signal(str)
    loading_changed = Signal(bool)

    def __init__(self, catalog, columns, parent=None):
        super().__init__(parent)
        self.catalog = catalog
        self.columns = list(columns)
        self._loader = None
        self._generation = 0
        self._active = 0
        self._root = Node({}, True, complete=True)

    def set_loader(self, loader):
        """``loader(node, cursor)`` retorna ``(fn, kwargs)`` ou ``None`` para limpar."""
        self.beginResetModel()
        self._generation += 1
        self._active = 0
        self.loading_changed.emit(False)
        self._loader = loader
        self._root = Node({}, True, complete=loader is None)
        self.endResetModel()
        if loader is not None:
            self._request(self._root)

    def set_catalog(self, catalog):
        self.catalog = catalog
        self.set_loader(None)

    def node(self, index):
        return index.internalPointer() if _valid(index) else self._root

    def _index_of(self, node):
        if node is self._root:
            return QModelIndex()
        return self.createIndex(node.row, 0, node)

    def _request(self, node):
        if (
            self._loader is None
            or node.complete
            or node.loading
            or self.catalog is None
        ):
            return
        fn, kwargs = self._loader(node)
        generation = self._generation
        node.loading = True
        self._active += 1
        if self._active == 1:
            self.loading_changed.emit(True)
        if node.cursor is not None:
            kwargs = {**kwargs, "after": node.cursor}
        self.catalog.read(
            fn,
            **kwargs,
            limit=PAGE,
            on_result=lambda page: self._loaded(generation, node, page),
            on_error=lambda message: self._error(generation, node, message),
        )

    def _done(self, node):
        node.loading = False
        self._active -= 1
        if self._active == 0:
            self.loading_changed.emit(False)

    def _loaded(self, generation, node, page):
        if generation != self._generation:
            return
        self._done(node)
        items = page["itens"]
        if items:
            start = len(node.children)
            self.beginInsertRows(self._index_of(node), start, start + len(items) - 1)
            for offset, item in enumerate(items):
                folder = bool(item.get("pasta", item.get("tem_filhos", False)))
                node.children.append(
                    Node(item, folder, node, start + offset, complete=not folder)
                )
            self.endInsertRows()
        node.cursor = page["proximo_cursor"]
        node.complete = node.cursor is None

    def _error(self, generation, node, message):
        if generation != self._generation:
            return
        self._done(node)
        node.complete = True
        self.failed.emit(message)

    # API do modelo
    def index(self, row, column, parent=None):
        node = self.node(parent)
        if 0 <= row < len(node.children) and 0 <= column < len(self.columns):
            return self.createIndex(row, column, node.children[row])
        return QModelIndex()

    def parent(self, index=None):
        if index is None:
            return super().parent()
        if not index.isValid():
            return QModelIndex()
        node = index.internalPointer()
        if node.parent is None or node.parent is self._root:
            return QModelIndex()
        return self.createIndex(node.parent.row, 0, node.parent)

    def rowCount(self, parent=None):
        if _valid(parent) and parent.column() > 0:
            return 0
        return len(self.node(parent).children)

    def columnCount(self, parent=None):
        return len(self.columns)

    def hasChildren(self, parent=None):
        node = self.node(parent)
        return node.folder and (bool(node.children) or not node.complete)

    def canFetchMore(self, parent=None):
        node = self.node(parent)
        return node.folder and not node.complete and not node.loading

    def fetchMore(self, parent=None):
        self._request(self.node(parent))

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        node = index.internalPointer()
        column = self.columns[index.column()]
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            return column.display(node.data)
        if role == Qt.TextAlignmentRole and column.numeric:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.AccessibleTextRole:
            return f"{column.header}: {column.display(node.data)}"
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.columns[section].header
        return None
