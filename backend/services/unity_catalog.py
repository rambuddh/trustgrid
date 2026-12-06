from __future__ import annotations

import logging
from typing import List, Dict, Any, Optional
from trustgrid.tg_db import (
    uc_catalogs,
    uc_schemas,
    uc_tables,
    uc_table_lineage,
    uc_column_lineage,
    uc_table_tags
)

class UnityCatalogService:
    def __init__(self, token: str, warehouse_id: str = ""):
        self.token = token
        self.warehouse_id = warehouse_id

    async def list_catalogs(self) -> List[str]:
        """Fetch all accessible catalogs."""
        return uc_catalogs(self.token, self.warehouse_id)

    async def list_schemas(self, catalog: str) -> List[str]:
        """Fetch all schemas in a catalog."""
        return uc_schemas(catalog, self.token, self.warehouse_id)

    async def list_tables(self, catalog: str, schema: str) -> List[str]:
        """Fetch all tables in a schema."""
        return uc_tables(catalog, schema, self.token, self.warehouse_id)

    async def get_lineage(self, table_fqn: str) -> Dict[str, Any]:
        """Fetch upstream and downstream lineage for a table."""
        table_lineage = uc_table_lineage(table_fqn, self.token, self.warehouse_id)
        column_lineage = uc_column_lineage(table_fqn, self.token, self.warehouse_id)
        return {
            "table_lineage": table_lineage.to_dict(orient="records") if table_lineage is not None else [],
            "column_lineage": column_lineage.to_dict(orient="records") if column_lineage is not None else []
        }

    async def get_table_metadata(self, table_fqn: str) -> Dict[str, Any]:
        """Fetch comprehensive metadata including tags."""
        tags = uc_table_tags(table_fqn, self.token, self.warehouse_id)
        # Simplified profile call for metadata layer
        return {
            "table_fqn": table_fqn,
            "tags": tags,
            "layer": tags.get("data_layer", "unknown")
        }
