from __future__ import annotations

import logging
from typing import List, Optional

from backend.schemas import Run, RunCreate
from trustgrid.services.execution_service import (
    execute_request,
    get_run_history,
    get_run_record,
    promote_and_trigger_next_queued_run
)

class ExecutionService:
    def __init__(self, token: str, warehouse_id: str = ""):
        self.token = token
        self.warehouse_id = warehouse_id

    async def trigger_run(self, run_in: RunCreate) -> dict:
        """Trigger a manual or scheduled rule execution."""
        return execute_request(self.token, self.warehouse_id, run_in.model_dump())

    async def get_history(self) -> List[Run]:
        """Retrieve historical run records."""
        df = get_run_history(self.token, self.warehouse_id)
        if df is None or df.empty:
            return []
        return [Run(**row.to_dict()) for _, row in df.iterrows()]

    async def get_run_status(self, run_id: str) -> Optional[Run]:
        """Fetch status and results for a specific run."""
        row = get_run_record(self.token, self.warehouse_id, run_id)
        if row is None:
            return None
        return Run(**row)

    async def release_queue(self, scope_key: str):
        """Release the next run in the queue for a given scope."""
        return promote_and_trigger_next_queued_run(self.token, self.warehouse_id, scope_key)
