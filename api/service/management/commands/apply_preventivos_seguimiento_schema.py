from django.core.management.base import BaseCommand
from django.db import connection, transaction


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS preventivo_cumplimientos (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  plan_id INTEGER NOT NULL REFERENCES preventivo_planes(id) ON DELETE RESTRICT,
  repuesto_id INTEGER NULL REFERENCES preventivo_plan_repuestos(id) ON DELETE RESTRICT,
  revision_item_id INTEGER NULL REFERENCES preventivo_revision_items(id) ON DELETE RESTRICT,
  ingreso_id INTEGER NULL REFERENCES ingresos(id) ON DELETE RESTRICT,
  cumplida_fecha DATE NOT NULL,
  origen TEXT NOT NULL CHECK (origen IN ('equipo','institucion','orden')),
  obligacion_key TEXT NOT NULL,
  evidencia TEXT NOT NULL,
  vigente BOOLEAN NOT NULL DEFAULT TRUE,
  anulado_en TIMESTAMPTZ NULL,
  anulado_por INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  anulacion_motivo TEXT NULL,
  created_by INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_preventivo_cumplimiento_origen CHECK (
    (origen = 'orden' AND ingreso_id IS NOT NULL) OR
    (origen <> 'orden' AND revision_item_id IS NOT NULL)
  ),
  CONSTRAINT chk_preventivo_cumplimiento_obligacion CHECK (
    (repuesto_id IS NULL AND obligacion_key = 'control_general') OR
    (repuesto_id IS NOT NULL AND obligacion_key = 'repuesto:' || repuesto_id::text)
  ),
  CONSTRAINT chk_preventivo_cumplimiento_anulacion CHECK (
    vigente OR (anulado_en IS NOT NULL AND NULLIF(TRIM(COALESCE(anulacion_motivo,'')), '') IS NOT NULL)
  )
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_preventivo_cumplimiento_ingreso_obligacion
  ON preventivo_cumplimientos(ingreso_id, obligacion_key)
  WHERE ingreso_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_preventivo_cumplimiento_plan_fecha
  ON preventivo_cumplimientos(plan_id, cumplida_fecha DESC);
CREATE INDEX IF NOT EXISTS ix_preventivo_cumplimiento_revision
  ON preventivo_cumplimientos(revision_item_id)
  WHERE revision_item_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_preventivo_cumplimiento_revision_obligacion
  ON preventivo_cumplimientos(revision_item_id, obligacion_key)
  WHERE revision_item_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS preventivo_seguimientos (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  revision_item_id INTEGER NOT NULL UNIQUE REFERENCES preventivo_revision_items(id) ON DELETE RESTRICT,
  plan_id INTEGER NOT NULL REFERENCES preventivo_planes(id) ON DELETE RESTRICT,
  customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE RESTRICT,
  device_id INTEGER NULL REFERENCES devices(id) ON DELETE SET NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente'
    CHECK (estado IN ('pendiente','programado','resuelto','cerrado')),
  fecha_programada DATE NULL,
  asignado_a INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  resultado TEXT NULL CHECK (resultado IN ('ok','no_controlado','retirado','otro')),
  detalle TEXT NULL,
  resuelto_en TIMESTAMPTZ NULL,
  resuelto_por INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_preventivo_seguimiento_fecha CHECK (
    estado <> 'programado' OR fecha_programada IS NOT NULL
  ),
  CONSTRAINT chk_preventivo_seguimiento_resuelto CHECK (
    estado NOT IN ('resuelto','cerrado') OR resuelto_en IS NOT NULL
  )
);
CREATE INDEX IF NOT EXISTS ix_preventivo_seguimientos_pendientes
  ON preventivo_seguimientos(customer_id, fecha_programada, id)
  WHERE estado IN ('pendiente','programado');
"""


class Command(BaseCommand):
    help = "Crea el registro de cumplimientos y seguimientos de preventivos"

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            self.stderr.write("El esquema de preventivos requiere PostgreSQL.")
            return
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(SCHEMA_SQL)
        self.stdout.write("APLICADO OK: preventivos (cumplimientos y seguimientos)")
