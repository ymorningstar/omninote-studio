"""DuckDB table loading and deterministic SQL routing for numeric questions.

The router does not call a model to do arithmetic. It recognizes an aggregation
intent, maps words to real columns, prints the SQL, and executes it in DuckDB.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import duckdb

AGGREGATIONS = {
    "average": ("avg", "mean", "average"),
    "total": ("total", "sum", "revenue", "spend", "count by"),
    "count": ("how many", "number of", "count"),
    "max": ("highest", "maximum", "max", "largest"),
    "min": ("lowest", "minimum", "min", "smallest"),
}
NUMERIC_TYPES = ("INT", "BIGINT", "HUGEINT", "DOUBLE", "DECIMAL", "FLOAT", "REAL", "SMALLINT", "TINYINT")


class DuckError(RuntimeError):
    pass


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_]+", "_", value.lower()).strip("_")
    return cleaned or "table"


@dataclass(frozen=True)
class TableInfo:
    name: str
    title: str
    rows: int
    columns: tuple[str, ...]
    numeric_columns: tuple[str, ...]


class TableStore:
    def __init__(self, path: str | Path = "omninote.duckdb"):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = duckdb.connect(self.path)

    def close(self) -> None:
        self._conn.close()

    def _unique_name(self, title: str) -> str:
        base = _slug(Path(title).stem)
        name = base
        counter = 1
        existing = {row[0] for row in self._conn.execute("SHOW TABLES").fetchall()}
        while name in existing:
            counter += 1
            name = f"{base}_{counter}"
        return name

    def load(self, path: str | Path, title: str | None = None) -> TableInfo:
        path = Path(path)
        if not path.is_file():
            raise DuckError(f"table file not found: {path}")
        title = title or path.stem
        name = self._unique_name(title)
        try:
            if path.suffix.lower() == ".csv":
                self._conn.execute(
                    f'CREATE TABLE "{name}" AS SELECT * FROM read_csv_auto(?)', [str(path)]
                )
            elif path.suffix.lower() in {".xlsx", ".xlsm"}:
                self._load_xlsx(path, name)
            else:
                raise DuckError("DuckDB routing supports CSV and XLSX")
        except duckdb.Error as error:
            raise DuckError(f"cannot load {path.name}: {error}") from error
        rows = self._conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
        columns = self._column_info(name)
        return TableInfo(
            name=name,
            title=title,
            rows=int(rows),
            columns=tuple(column[0] for column in columns),
            numeric_columns=tuple(column[0] for column in columns if column[1] in NUMERIC_TYPES),
        )

    def _load_xlsx(self, path: Path, name: str) -> None:
        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True)
        sheet = workbook.active
        rows = list(sheet.iter_rows(values_only=True))
        workbook.close()
        if not rows:
            raise DuckError("worksheet is empty")
        headers = [str(cell) if cell is not None else f"column_{index}" for index, cell in enumerate(rows[0])]
        placeholders = ",".join("?" for _ in headers)
        self._conn.execute(
            f'CREATE TABLE "{name}" ({", ".join(f"{_quote(header)}" + " VARCHAR" for header in headers)})'
        )
        data = [tuple("" if cell is None else cell for cell in row) for row in rows[1:]]
        if data:
            self._conn.executemany(f'INSERT INTO "{name}" VALUES ({placeholders})', data)
        # Let DuckDB infer numeric columns without losing values.
        for column in headers:
            try:
                self._conn.execute(
                    f'ALTER TABLE "{name}" ALTER COLUMN {_quote(column)} TYPE DOUBLE USING TRY_CAST({_quote(column)} AS DOUBLE)'
                )
            except duckdb.Error:
                pass

    def _column_info(self, table: str) -> list[tuple[str, str]]:
        rows = self._conn.execute(f'DESCRIBE "{table}"').fetchall()
        return [(row[0], str(row[1]).upper()) for row in rows]

    def tables(self) -> list[TableInfo]:
        names = [row[0] for row in self._conn.execute("SHOW TABLES").fetchall()]
        result = []
        for name in sorted(names):
            columns = self._column_info(name)
            rows = self._conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            result.append(
                TableInfo(
                    name=name,
                    title=name.replace("_", " "),
                    rows=int(rows),
                    columns=tuple(column[0] for column in columns),
                    numeric_columns=tuple(column[0] for column in columns if column[1] in NUMERIC_TYPES),
                )
            )
        return result

    def route(self, question: str, *, table: str | None = None) -> dict | None:
        lowered = question.lower()
        chosen = self._choose_table(lowered, table)
        if chosen is None:
            return None
        info = next((item for item in self.tables() if item.name == chosen), None)
        if info is None or not info.numeric_columns:
            return None
        yen = any(word in lowered for word in ("total", "sum", "average", "mean", "count", "how many", "highest", "lowest", "max", "min", "top"))
        if not yen:
            return None

        metric = self._match_column(lowered, info.numeric_columns)
        if metric is None:
            metric = info.numeric_columns[0]
        aggregate = "sum"
        if any(word in lowered for word in ("average", "mean", "avg")):
            aggregate = "avg"
        elif any(word in lowered for word in ("how many", "number of", "count")):
            aggregate = "count"
        elif any(word in lowered for word in ("highest", "maximum", "max", "largest", "top")):
            aggregate = "sum"
        elif any(word in lowered for word in ("lowest", "minimum", "min", "smallest")):
            aggregate = "sum"

        group = None
        group_match = re.search(r"\b(?:by|per|for each)\s+([a-z0-9 _-]+)", lowered)
        if group_match:
            candidate = group_match.group(1).strip()
            group = self._match_column(candidate, [column for column in info.columns if column not in info.numeric_columns])
        if group is None:
            categorical = [column for column in info.columns if column not in info.numeric_columns]
            mentioned = [column for column in categorical if column.lower().replace("_", " ") in lowered]
            group = mentioned[0] if mentioned else None

        table_sql = f'"{info.name}"'
        if aggregate == "count":
            expression = "COUNT(*) AS count"
            order = "count"
        else:
            expression = f'{aggregate.upper()}({_quote(metric)}) AS {aggregate}_{_slug(metric)}'
            order = f"{aggregate}_{_slug(metric)}"
        if group:
            sql = (
                f"SELECT {_quote(group)} AS {_slug(group)}, {expression} FROM {table_sql}"
                f" GROUP BY {_quote(group)} ORDER BY {order} DESC LIMIT 20"
            )
        else:
            sql = f"SELECT {expression} FROM {table_sql}"

        try:
            cursor = self._conn.execute(sql)
            columns = [description[0] for description in cursor.description]
            rows = cursor.fetchall()
        except duckdb.Error as error:
            raise DuckError(f"SQL failed: {error}") from error
        return {
            "kind": "sql",
            "table": info.name,
            "sql": sql,
            "columns": columns,
            "rows": [list(row) for row in rows],
            "metric": metric,
            "aggregation": aggregate,
            "group": group,
            "explanation": f"{aggregate} of {metric}" + (f" by {group}" if group else ""),
        }

    def _choose_table(self, lowered: str, table: str | None) -> str | None:
        tables = self.tables()
        if not tables:
            return None
        if table:
            return table if any(item.name == table for item in tables) else None
        best: tuple[int, str] | None = None
        for info in tables:
            haystack = " ".join([info.name, *info.columns]).replace("_", " ").lower()
            score = 0
            for word in set(re.findall(r"[a-z]{3,}", lowered)):
                if word in haystack:
                    score += len(word)
            if score and (best is None or score > best[0]):
                best = (score, info.name)
        return best[1] if best else None

    @staticmethod
    def _match_column(text: str, columns: tuple[str, ...] | list[str]) -> str | None:
        normalized = text.replace("_", " ").lower()
        best: tuple[int, str] | None = None
        for column in columns:
            label = column.replace("_", " ").lower()
            if label in normalized:
                score = len(label)
            else:
                words = [word for word in label.split() if len(word) > 3 and word in normalized]
                score = sum(len(word) for word in words)
            if score and (best is None or score > best[0]):
                best = (score, column)
        return best[1] if best else None


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'
