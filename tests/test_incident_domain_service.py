from trustgrid.domain.incidents.service import group_incidents_by_table


def test_group_incidents_by_table_counts_and_sorts():
    rows = [
        {'table_fqn': 'a.b.c', 'severity': 'critical', 'owner': 'x'},
        {'table_fqn': 'a.b.c', 'severity': 'warning', 'owner': 'y'},
        {'table_fqn': 'x.y.z', 'severity': 'warning', 'owner': 'x'},
    ]
    grouped = group_incidents_by_table(rows)
    assert grouped[0]['table_fqn'] == 'a.b.c'
    assert grouped[0]['incident_count'] == 2
    assert grouped[0]['critical_count'] == 1
