"""Lectura explícita del maestro ERP. No contiene operaciones de escritura."""
import os
import re

from django.conf import settings


def bejerman_environment():
    wsdl = str(getattr(settings, 'BEJERMAN_WSDL_URL', '') or '')
    return 'TEST' if 'bejerman-sdk-ws-test' in wsdl.lower() else 'PROD'


def validate_repuestos_environment():
    environment = bejerman_environment()
    if not str(getattr(settings, 'BEJERMAN_WSDL_URL', '') or '').strip():
        raise ValueError('Falta configurar el WSDL de Bejerman.')
    module = os.environ.get('DJANGO_SETTINGS_MODULE', 'app.settings')
    if environment == 'PROD' and module not in ('app.settings_prod', 'app.settings_internet'):
        raise ValueError('El entorno de desarrollo exige Bejerman TEST para repuestos.')
    return environment


def read_bejerman_rows(sql, company_key='SEPID'):
    if company_key != 'SEPID':
        raise ValueError('El catálogo de repuestos utiliza únicamente SEPID.')
    environment = validate_repuestos_environment()
    configured = str(getattr(settings, 'BEJERMAN_REPUESTOS_SQL_ENV', '') or '').upper()
    database = str(getattr(settings, 'BEJERMAN_REPUESTOS_SQL_DATABASE', '') or '').strip()
    settings_module = os.environ.get('DJANGO_SETTINGS_MODULE', 'app.settings')
    if environment == 'PROD' and settings_module not in ('app.settings_prod', 'app.settings_internet'):
        raise ValueError('El entorno de desarrollo exige Bejerman TEST para repuestos.')
    if configured != environment or not database:
        raise ValueError('Configure explícitamente la base SQL y el entorno TEST/PROD de repuestos.')
    if not re.fullmatch(r'[A-Za-z0-9_\-]+', database):
        raise ValueError('Nombre de base Bejerman inválido.')
    expected_database = {'TEST': 'SBDPSEP', 'PROD': 'SBDASEP'}[environment]
    if database.upper() != expected_database:
        raise ValueError(f'La base de repuestos SEPID para {environment} debe ser {expected_database}.')
    if not re.match(r'^\s*(SELECT|WITH)\b', sql, re.I) or re.search(
        r'\b(INSERT|UPDATE|DELETE|MERGE|EXEC|DROP|ALTER|CREATE|TRUNCATE|INTO)\b', sql, re.I
    ):
        raise ValueError('El lector de repuestos admite exclusivamente consultas SELECT.')
    from .bejerman_delivery import _remote_bejerman_sql_csv
    outcome = {}
    rows = _remote_bejerman_sql_csv(
        sql.replace('{database}', '[' + database + ']'), company_key=company_key, outcome=outcome,
    )
    if outcome.get('status') not in ('ok', 'success'):
        raise RuntimeError('No se pudo completar la lectura Bejerman: ' + str(outcome.get('status', 'sin evidencia')))
    return rows
