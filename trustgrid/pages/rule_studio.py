from __future__ import annotations

from dash import dcc, html, dash_table
import dash_bootstrap_components as dbc

from .shared import page_header, section_intro, TABLE_STYLE


def rule_studio_page():
    return html.Div([
        dcc.Store(id='rule-studio-state', storage_type='session', data={}),
        page_header('Rule Studio', 'Operate as an AI QA data engineer: learn from failures, recommend reusable controls, and promote high-confidence actions.', eyebrow='Reusable QA authoring'),
        dbc.Row([dbc.Col(html.Div([
            section_intro('Studio metrics', 'Canonical framework objects, recommendation queue, and continuously learned signals.'),
            dbc.Row([
                dbc.Col(html.Div(id='rs-count-templates', className='kpi-card'), md=3),
                dbc.Col(html.Div(id='rs-count-instances', className='kpi-card'), md=3),
                dbc.Col(html.Div(id='rs-count-runs', className='kpi-card'), md=3),
                dbc.Col(html.Div(id='rs-count-failures', className='kpi-card'), md=3),
            ], className='g-3'),
        ], className='surface-card'), md=12)], className='mb-3'),
        dbc.Row([
            dbc.Col(html.Div([
                section_intro('Working dataset', 'Rule Studio should start from the dataset selected in Explorer and automatically prepare the next QA actions.'),
                html.Div(id='rule-studio-selected-table', className='card-copy mb-2'),
                html.Div(id='rule-studio-table-context', className='card-copy mb-3'),
                html.Div(id='rule-studio-layer-badge-wrap', className='mb-3'),
                html.Div(id='rule-studio-schema-summary', className='card-copy'),
            ], className='surface-card h-100'), md=5),
            dbc.Col(html.Div([
                section_intro('AI QA engineer plan', 'The system proposes a reusable QA pack, control priorities, and next-step actions for the selected dataset.'),
                html.Div(id='rule-studio-plan-summary', className='card-copy mb-3'),
                html.Div(id='rule-studio-plan-checks', className='mb-3'),
                dbc.Row([
                    dbc.Col(dbc.Button('Generate QA plan', id='rule-studio-generate-plan', color='primary', className='w-100'), md=4),
                    dbc.Col(dbc.Button('Run structured AI task', id='rule-studio-run-ai', color='light', className='w-100'), md=4),
                    dbc.Col(dbc.Button('Promote selected recommendations', id='rule-studio-promote-pack', color='light', className='w-100'), md=4),
                ], className='g-2'),
                html.Div(id='rule-studio-ai-output', className='card-copy mt-3'),
            ], className='surface-card h-100'), md=7),
        ], className='g-4 mb-4'),
        dbc.Row([
            dbc.Col(html.Div([
                section_intro('AI QA engineer command center', 'Edit the structured instruction only when you want to override the default plan. Otherwise the selected dataset context should drive the run automatically.'),
                dcc.Textarea(id='rule-studio-command', className='dash-textarea', value='Generate a reusable quality pack and next-step recommendations for the selected dataset', style={'width': '100%', 'height': '160px'}),
            ], className='surface-card h-100'), md=5),
            dbc.Col(html.Div([
                section_intro('Promotion queue', 'Recommendations ready to become reusable templates, instances, or pack changes for the selected dataset.'),
                dash_table.DataTable(id='rule-studio-rec-grid', data=[], columns=[{'name': 'Title', 'id': 'title'}, {'name': 'Rule Type', 'id': 'rule_type'}, {'name': 'Column', 'id': 'column_name'}, {'name': 'Priority', 'id': 'priority'}, {'name': 'Confidence', 'id': 'confidence_score'}, {'name': 'Pack', 'id': 'pack_name'}], row_selectable='multi', selected_rows=[], page_size=10, style_table={'overflowX': 'auto'}, **TABLE_STYLE),
            ], className='surface-card h-100'), md=7),
        ], className='g-4 mb-4'),
        dbc.Row([dbc.Col(html.Div([
            section_intro('Recommendation detail', 'Review why this recommendation exists, what it applies to, and what parameters will be promoted.'),
            html.Div(id='rule-studio-rec-detail', className='card-copy'),
        ], className='surface-card'), md=12)], className='g-4'),
    ], className='page-fade')
