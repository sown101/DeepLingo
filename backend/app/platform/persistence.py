from typing import Any


class V3Repository:
    schema = "v3"
    table_name: str

    def __init__(self, client: Any):
        self.client = client

    @property
    def qualified_table_name(self) -> str:
        return f"{self.schema}.{self.table_name}"

    def table(self) -> Any:
        if hasattr(self.client, "schema"):
            return self.client.schema(self.schema).table(self.table_name)
        return self.client.table(self.qualified_table_name)



def select_rows(client: Any, table: str, columns: str, *, filters: dict[str, str], limit: int = 5000,
                in_filter: tuple[str, list[str]] | None = None, schema: str = "v3") -> list[dict]:
    """Plain filtered read used by per-module data exports; every filter is an equality."""
    query = (client.schema(schema).table(table) if hasattr(client, "schema")
             else client.table(f"{schema}.{table}")).select(columns)
    for column, value in filters.items():
        query = query.eq(column, value)
    if in_filter is not None:
        column, values = in_filter
        if not values:
            return []
        query = query.in_(column, values)
    return list(query.limit(limit).execute().data or [])
