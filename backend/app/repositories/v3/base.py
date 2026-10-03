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

