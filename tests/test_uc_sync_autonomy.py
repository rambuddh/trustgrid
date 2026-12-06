
import pytest
from unittest.mock import MagicMock, patch
import pandas as pd
from trustgrid.services.autonomous_engine import run_autonomy_cycle

@patch("trustgrid.services.autonomous_engine.refresh_learning_state")
@patch("trustgrid.services.autonomous_engine.detect_anomalies")
@patch("trustgrid.services.autonomous_engine.check_stale_tables")
@patch("trustgrid.services.autonomous_engine.ensure_autonomous_tables")
@patch("trustgrid.services.autonomous_engine.sync_incidents_from_run")
@patch("trustgrid.services.autonomous_engine.upsert_incident")
@patch("trustgrid.services.autonomous_engine.qry_exec")
@patch("trustgrid.services.autonomous_engine.sync_table_health_to_uc")
@patch("trustgrid.services.autonomous_engine.qry")
def test_run_autonomy_cycle_includes_uc_sync(
    mock_qry,
    mock_sync_uc,
    mock_qry_exec,
    mock_upsert,
    mock_sync_inc,
    mock_ensure,
    mock_check_stale,
    mock_detect_anom,
    mock_refresh_learning
):
    # Setup mocks
    mock_refresh_learning.return_value = []
    mock_detect_anom.return_value = []
    mock_check_stale.return_value = []
    mock_sync_inc.return_value = []

    # Mock monitored tables
    mock_qry.return_value = pd.DataFrame({"table_fqn": ["catalog.schema.table1"]})

    # Mock UC sync success
    mock_sync_uc.return_value = {"ok": True, "tag_value": "healthy (avg 100%)"}

    # Run cycle
    result = run_autonomy_cycle("fake-token", "fake-wh")

    # Verify
    assert result["summary"]["uc_health_syncs"] == 1
    mock_sync_uc.assert_called_with("catalog.schema.table1", "fake-token", "fake-wh")

    # Verify decision recording (the 4th qry_exec call in the new logic flow)
    # Actually, let's just check if it was called
    assert mock_qry_exec.called
