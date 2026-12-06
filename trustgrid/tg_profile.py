from __future__ import annotations

try:
    from .tg_models import ColumnProfile, TableProfile
except ImportError:
    from tg_models import ColumnProfile, TableProfile


def infer_semantics(column_name: str, data_type: str, sample_values: list[str] | None = None) -> list[str]:
    name = (column_name or '').lower()
    dtype = (data_type or '').lower()
    semantics: list[str] = []
    if 'email' in name:
        semantics.append('email')
    if any(x in name for x in ['phone', 'mobile']):
        semantics.append('phone')
    if any(x in name for x in ['country', 'state', 'status', 'type', 'category']):
        semantics.append('enum_candidate')
    if name.endswith('_id') or name == 'id' or name.endswith('key'):
        semantics.append('identifier')
    if any(x in name for x in ['date', 'time', 'ts', 'timestamp', 'created', 'updated']):
        semantics.append('freshness_candidate')
    if any(x in name for x in ['amount', 'price', 'total', 'qty', 'quantity', 'score', 'rate']):
        semantics.append('measure')
    if 'string' in dtype and any(x in name for x in ['code', 'sku', 'zip']):
        semantics.append('format_candidate')
    return semantics


def build_profile_from_table_details(table_fqn: str, detail: dict, table_tags: dict = None, column_tags: dict = None) -> TableProfile:
    cols = detail.get('columns', []) or []
    row_count = detail.get('row_count')
    profile_cols: list[ColumnProfile] = []
    for c in cols:
        name = c.get('name', '')
        dtype = c.get('type', 'string')
        semantics = infer_semantics(name, dtype)
        profile_cols.append(ColumnProfile(
            name=name,
            data_type=dtype,
            nullable=True,
            inferred_semantics=semantics,
            likely_key='identifier' in semantics,
            likely_freshness_column='freshness_candidate' in semantics,
        ))
    notes = []
    if row_count is None:
        notes.append('Row count unavailable from metadata; AI suggestions are based on schema semantics only.')
    if not profile_cols:
        notes.append('No columns were returned from Unity Catalog for this table.')
    return TableProfile(
        table_fqn=table_fqn,
        row_count=row_count,
        columns=profile_cols,
        notes=notes,
        table_tags=table_tags or {},
        column_tags=column_tags or {},
    )


def profile_summary_text(profile: TableProfile) -> str:
    lines = [f'TABLE: {profile.table_fqn}', f'ROW_COUNT: {profile.row_count}']
    if profile.table_tags:
        lines.append(f"TABLE_TAGS: {profile.table_tags}")
    for c in profile.columns[:60]:
        col_tags = profile.column_tags.get(c.name, [])
        tag_str = f" tags={col_tags}" if col_tags else ""
        lines.append(f"- {c.name} ({c.data_type}) semantics={','.join(c.inferred_semantics)} likely_key={c.likely_key} likely_freshness={c.likely_freshness_column}{tag_str}")
    return '\n'.join(lines)
