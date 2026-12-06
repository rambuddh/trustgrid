import trustgrid.qa_platform_validation_notebook as nb


def test_validation_entrypoint_exports_runner():
    assert callable(nb.run_validation_suite)
