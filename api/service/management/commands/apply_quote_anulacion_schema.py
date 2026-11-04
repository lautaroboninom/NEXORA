from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = (
        "Agrega el estado 'anulado' al enum quote_estado y las columnas que registran "
        "quién anuló una versión, cuándo y por qué"
    )

    def handle(self, *args, **opts):
        if connection.vendor != "postgresql":
            self.stdout.write("SKIP: comando disponible solo para PostgreSQL.")
            return

        # Sin transacción explícita a propósito: los comandos corren en autocommit y
        # PostgreSQL no deja usar un valor de enum recién agregado dentro de la misma
        # transacción que lo agregó. Como los requests corren con ATOMIC_REQUESTS, el
        # valor tiene que quedar commiteado antes de que la app lo escriba.
        with connection.cursor() as cur:
            cur.execute("ALTER TYPE quote_estado ADD VALUE IF NOT EXISTS 'anulado'")
            # El motivo es lo que le llega a Cobranzas cuando se anula un presupuesto
            # que ya podía estar facturado: queda en la versión anulada para que el
            # historial explique por qué se dejó sin efecto.
            cur.execute("ALTER TABLE quotes ADD COLUMN IF NOT EXISTS anulacion_motivo TEXT")
            cur.execute("ALTER TABLE quotes ADD COLUMN IF NOT EXISTS fecha_anulado TIMESTAMPTZ")
            cur.execute(
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS anulado_por INTEGER "
                "REFERENCES users(id) ON DELETE SET NULL"
            )

        self.stdout.write(
            self.style.SUCCESS(
                "Estado 'anulado' y columnas anulacion_motivo, fecha_anulado y anulado_por disponibles en quotes."
            )
        )
