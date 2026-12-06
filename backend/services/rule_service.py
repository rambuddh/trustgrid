from __future__ import annotations

import logging
from typing import List, Optional

from backend.schemas import Rule, RuleCreate
from trustgrid.tg_rules import br_list, br_create, br_delete, br_get
from trustgrid.services.rule_service import rule_exists

class RuleService:
    def __init__(self, token: str, warehouse_id: str = ""):
        self.token = token
        self.warehouse_id = warehouse_id

    async def list_rules(self, category: Optional[str] = None) -> List[Rule]:
        """Fetch all rules, optionally filtered by category."""
        df = br_list(self.token, warehouse_id=self.warehouse_id)
        if df is None or df.empty:
            return []
        if category:
            df = df[df["category"].str.lower() == category.lower()]

        rules = []
        for _, row in df.iterrows():
            # Handle potential mapping differences between Delta and Pydantic
            data = row.to_dict()
            rules.append(Rule(**data))
        return rules

    async def create_rule(self, rule_in: RuleCreate) -> str:
        """Create a new rule template."""
        return br_create(rule_in.model_dump(), self.token)

    async def delete_rule(self, rule_id: str) -> bool:
        """Remove a rule by ID."""
        return br_delete(rule_id, self.token)

    async def get_rule(self, rule_id: str) -> Optional[Rule]:
        """Retrieve a specific rule definition."""
        row = br_get(rule_id, self.token)
        if row is None:
            return None
        return Rule(**row)
