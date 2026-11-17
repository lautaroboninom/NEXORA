# service/serializers.py
from rest_framework import serializers
from .models import Ingreso, Quote, Customer, Device, Marca, Model as DeviceModel, IngresoMedia


# --- ModelSerializers base (lo que ya usabas) ---
class IngresoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ingreso
        fields = "__all__"


class QuoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Quote
        fields = "__all__"


class CustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = "__all__"


class DeviceListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Device
        # Usar nombres de campo Django (FKs), no los *_id internos
        fields = (
            "id", "customer", "marca", "model",
            "numero_serie", "numero_interno", "tipo_equipo", "variante",
            "garantia_vence", "alquilado", "alquiler_a", "ubicacion_id",
        )


class MarcaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Marca
        fields = "__all__"


class ModelSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeviceModel
        fields = "__all__"


# --- NUEVOS: útiles para endpoints de lista/detalle que devuelven dicts (SQL crudo) ---

class IngresoListItemSerializer(serializers.Serializer):
    estado_revision_tecnica = serializers.CharField(required=False, allow_null=True)
    """
    Útil para endpoints tipo:
      PendientesGeneral, PendientesPresupuesto, Presupuestados,
      AprobadosParaReparar, AprobadosYReparados, Liberados, GeneralEquipos, etc.
    Matchea las columnas que ya entrega el back y que espera el front.
    """
    id = serializers.IntegerField()
    device_id = serializers.IntegerField(required=False, allow_null=True)
    customer_id = serializers.IntegerField(required=False, allow_null=True)
    estado = serializers.CharField()
    presupuesto_estado = serializers.CharField(allow_null=True, required=False)
    resolucion = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    # Cambio de equipo: el modal de salida se abre desde estos listados y necesita saber
    # qué equipo se entregó, no sólo que la resolución fue 'cambio'.
    serial_cambio = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    device_cambio_id = serializers.IntegerField(allow_null=True, required=False)
    cambio_destino_viejo = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    # Una parte de pago no tiene equipo entregado: sin esta marca el listado la muestra
    # como si el cambio no estuviera registrado.
    cambio_sin_entrega = serializers.BooleanField(required=False, default=False)
    # La orden de cambio de equipos que tiene a la OS: mientras no se aplique, la OS no sale.
    cambio_orden_id = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    cambio_orden_numero = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    cambio_orden_aplicada = serializers.BooleanField(required=False, default=False)
    motivo = serializers.CharField(required=False, allow_blank=True)
    fecha_ingreso = serializers.DateTimeField(required=False, allow_null=True)
    razon_social = serializers.CharField(allow_blank=True, required=False)
    # 'Particular' y 'MG BIO' son clientes contenedores: sin el dueño, la columna
    # Cliente de los listados no dice de quién es el equipo.
    propietario_nombre = serializers.CharField(allow_blank=True, allow_null=True, required=False)
    # El cliente con el que entró el equipo: es el de la OS aunque hoy sea de otro.
    cliente_original_nombre = serializers.CharField(allow_blank=True, allow_null=True, required=False)
    numero_serie = serializers.CharField(allow_blank=True, required=False)
    numero_interno = serializers.CharField(allow_blank=True, required=False)
    marca = serializers.CharField(allow_blank=True, required=False)
    modelo = serializers.CharField(allow_blank=True, required=False)
    tipo_equipo = serializers.CharField(allow_blank=True, required=False)
    equipo_variante = serializers.CharField(allow_blank=True, required=False, allow_null=True)
    fecha_servicio = serializers.DateTimeField(required=False, allow_null=True)
    fecha_entrega = serializers.DateTimeField(required=False, allow_null=True)
    fecha_aprobado = serializers.DateTimeField(required=False, allow_null=True)
    
    # Campos opcionales que algunas vistas ya traen
    fecha_reparado = serializers.DateTimeField(required=False, allow_null=True)
    fecha_listo = serializers.DateTimeField(required=False, allow_null=True)
    presupuesto_numero = serializers.CharField(required=False, allow_blank=True)
    presupuesto_monto = serializers.FloatField(required=False, allow_null=True)
    presupuesto_moneda = serializers.CharField(required=False, allow_blank=True)
    presupuesto_fecha_emision = serializers.DateTimeField(required=False, allow_null=True)
    presupuesto_fecha_envio = serializers.DateTimeField(required=False, allow_null=True)
    ubicacion_id = serializers.IntegerField(required=False, allow_null=True)
    ubicacion_nombre = serializers.CharField(required=False, allow_blank=True)
    asignado_a = serializers.IntegerField(required=False, allow_null=True)
    asignado_a_nombre = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    tecnico = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    tecnico_nombre = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    # Condición de derivado separada del estado operativo de la OS.
    derivacion_activa = serializers.BooleanField(required=False, default=False)
    derivacion_id = serializers.IntegerField(required=False, allow_null=True)
    derivacion_estado = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    derivacion_proveedor_id = serializers.IntegerField(required=False, allow_null=True)
    derivacion_proveedor = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    derivacion_fecha = serializers.DateField(required=False, allow_null=True)

    # Campos opcionales para búsquedas por accesorios
    accesorio_nombre = serializers.CharField(required=False, allow_blank=True)
    referencia = serializers.CharField(required=False, allow_blank=True)

    # Flags opcionales
    derivado_devuelto = serializers.BooleanField(required=False)
    # Las garantías viajan con la fila porque el front repite el corte de presupuesto
    # antes de habilitar el botón de liberar (release-flow.js): sin ellas no puede saber
    # si la reparación se cobra.
    garantia_fabrica = serializers.BooleanField(required=False)
    garantia_reparacion = serializers.BooleanField(required=False)
    mg_estado = serializers.CharField(allow_blank=True, required=False)
    mg_inactivo_venta = serializers.BooleanField(required=False)
    es_propietario_mg = serializers.BooleanField(required=False)
    es_cliente_mg_owner = serializers.BooleanField(required=False)
    tiene_codigo_mg = serializers.BooleanField(required=False)


class IngresoDetailSerializer(serializers.Serializer):
    # Identificación / estados
    id = serializers.IntegerField()
    os = serializers.CharField()
    motivo = serializers.CharField()
    empresa_bejerman = serializers.CharField(allow_blank=True, required=False)
    empresa_facturar = serializers.CharField(allow_blank=True, required=False)
    permite_reparacion = serializers.BooleanField(required=False)
    estado = serializers.CharField()
    presupuesto_estado = serializers.CharField(allow_null=True)
    derivacion_activa = serializers.BooleanField(required=False, default=False)
    derivacion_id = serializers.IntegerField(required=False, allow_null=True)
    derivacion_estado = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    derivacion_proveedor_id = serializers.IntegerField(required=False, allow_null=True)
    derivacion_proveedor = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    derivacion_fecha = serializers.DateField(required=False, allow_null=True)
    presupuesto_rechazado_cobro_neto = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True, required=False)
    presupuesto_rechazado_quote_id = serializers.IntegerField(allow_null=True, required=False)
    fecha_ingreso = serializers.DateTimeField()
    fecha_servicio = serializers.DateTimeField(allow_null=True, required=False)
    fecha_entrega = serializers.DateTimeField(allow_null=True, required=False)
    remito_salida = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    remito_salida_bejerman = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    factura_numero = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    ris = serializers.DictField(required=False)
    garantia_reparacion = serializers.BooleanField(required=False)
    garantia_reparacion_trabajos = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    faja_garantia = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    etiq_garantia_ok = serializers.BooleanField(required=False)
    remito_ingreso = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    alquilado = serializers.BooleanField(required=False)
    alquiler_a = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    alquiler_remito = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    alquiler_fecha = serializers.DateField(allow_null=True, required=False)

    # Textos de ingreso + técnico
    informe_preliminar   = serializers.CharField(allow_null=True, allow_blank=True)
    descripcion_problema = serializers.CharField(allow_null=True, allow_blank=True)
    trabajos_realizados  = serializers.CharField(allow_null=True, allow_blank=True)
    accesorios           = serializers.CharField(allow_null=True, allow_blank=True)
    comentarios          = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    equipo_variante      = serializers.CharField(allow_null=True, allow_blank=True, required=False)

    # Ubicación
    ubicacion_id = serializers.IntegerField(allow_null=True)
    ubicacion_nombre = serializers.CharField(allow_blank=True)

    # Equipo
    device_id = serializers.IntegerField()
    numero_serie = serializers.CharField()
    # MG / número interno del equipo
    numero_interno = serializers.CharField(allow_blank=True, required=False)
    mg_estado = serializers.CharField(allow_blank=True, required=False)
    mg_activo = serializers.BooleanField(required=False)
    mg_inactivo_venta = serializers.BooleanField(required=False)
    mg_inactivo_desde = serializers.DateTimeField(allow_null=True, required=False)
    mg_venta_fecha = serializers.DateTimeField(allow_null=True, required=False)
    mg_venta_factura_numero = serializers.CharField(allow_blank=True, required=False)
    mg_venta_remito_numero = serializers.CharField(allow_blank=True, required=False)
    mg_venta_observaciones = serializers.CharField(allow_blank=True, required=False)
    mg_venta_usuario_id = serializers.IntegerField(allow_null=True, required=False)
    mg_venta_customer_id = serializers.IntegerField(allow_null=True, required=False)
    mg_venta_customer_nombre = serializers.CharField(allow_blank=True, required=False)
    mg_venta_numero_alternativo = serializers.CharField(allow_blank=True, required=False)
    es_propietario_mg = serializers.BooleanField(required=False)
    vendido = serializers.BooleanField(required=False)
    garantia = serializers.BooleanField()
    marca_id = serializers.IntegerField()
    marca = serializers.CharField()
    model_id = serializers.IntegerField()
    modelo = serializers.CharField()
    # Tipo de equipo (opcional)
    tipo_equipo = serializers.CharField(allow_blank=True, required=False)
    tipo_equipo_nombre = serializers.CharField(allow_blank=True, required=False)

    # Cliente
    customer_id = serializers.IntegerField()
    es_cliente_mg_owner = serializers.BooleanField(required=False)
    razon_social = serializers.CharField()
    cod_empresa = serializers.CharField(allow_blank=True)
    telefono = serializers.CharField(allow_blank=True)
    # Cliente con el que entró el equipo, si después pasó a ser de otro (parte de pago, alta
    # de MG, venta). Es el cliente de la OS; `razon_social` es el dueño de hoy.
    cliente_original_id = serializers.IntegerField(allow_null=True, required=False)
    cliente_original_nombre = serializers.CharField(allow_blank=True, allow_null=True, required=False)
    cliente_original_cod_empresa = serializers.CharField(allow_blank=True, allow_null=True, required=False)
    cliente_original_cuit = serializers.CharField(allow_blank=True, allow_null=True, required=False)
    cliente_original_telefono = serializers.CharField(allow_blank=True, allow_null=True, required=False)

    # Asignación y propietario (opcionales)
    asignado_a = serializers.IntegerField(allow_null=True, required=False)
    asignado_a_nombre = serializers.CharField(allow_blank=True, allow_null=True, required=False)
    ingresado_por_id = serializers.IntegerField(allow_null=True, required=False)
    ingresado_por_nombre = serializers.CharField(allow_blank=True, allow_null=True, required=False)
    propietario_nombre = serializers.CharField(allow_blank=True, allow_null=True, required=False)
    propietario_contacto = serializers.CharField(allow_blank=True, allow_null=True, required=False)
    propietario_doc = serializers.CharField(allow_blank=True, allow_null=True, required=False)

    resolucion = serializers.CharField(allow_null=True, allow_blank=True)
    serial_cambio = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    # Detalle completo del cambio: equipo entregado, destino del que quedó y quién lo
    # registró. `serial_cambio` sigue siendo el snapshot de texto.
    cambio_equipo = serializers.DictField(allow_null=True, required=False)

    # Solicitud de asignación (opcional, calculado desde logs/tabla auxiliar)
    tecnico_solicitado_id = serializers.IntegerField(allow_null=True, required=False)
    tecnico_solicitado_nombre = serializers.CharField(allow_blank=True, required=False)
    baja_solicitada_id = serializers.IntegerField(allow_null=True, required=False)
    baja_solicitada_nombre = serializers.CharField(allow_blank=True, required=False)
    baja_solicitada_motivo = serializers.CharField(allow_blank=True, required=False)
    baja_solicitada_fecha = serializers.DateTimeField(allow_null=True, required=False)
    fechas_hitos = serializers.DictField(required=False)

class IngresoAccesorioItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    accesorio_id = serializers.IntegerField()
    accesorio_nombre = serializers.CharField()
    referencia = serializers.CharField(allow_null=True, allow_blank=True)
    descripcion = serializers.CharField(allow_null=True, allow_blank=True)


class IngresoDetailWithAccesoriosSerializer(IngresoDetailSerializer):
    accesorios_items = IngresoAccesorioItemSerializer(many=True, required=False)
    alquiler_accesorios_items = IngresoAccesorioItemSerializer(many=True, required=False)


class IngresoMediaItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    ingreso_id = serializers.IntegerField()
    usuario_id = serializers.IntegerField()
    usuario_nombre = serializers.CharField(allow_blank=True)
    comentario = serializers.CharField(allow_null=True, allow_blank=True)
    mime_type = serializers.CharField()
    size_bytes = serializers.IntegerField()
    width = serializers.IntegerField()
    height = serializers.IntegerField()
    original_name = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    url = serializers.CharField()
    thumbnail_url = serializers.CharField()
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()

class QuoteItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    tipo = serializers.CharField()  # 'repuesto' | 'mano_obra' | 'servicio'
    repuesto_id = serializers.IntegerField(allow_null=True, required=False)
    repuesto_codigo = serializers.CharField(allow_null=True, required=False)
    descripcion = serializers.CharField()
    qty = serializers.DecimalField(max_digits=10, decimal_places=2)
    precio_u = serializers.DecimalField(max_digits=12, decimal_places=2)
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2)
    costo_u_neto = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True, required=False)
    costo_total_neto = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True, required=False)
    stock_deposito = serializers.CharField(required=False)
    stock_partida = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    stock = serializers.JSONField(required=False, allow_null=True)


class QuoteVersionSummarySerializer(serializers.Serializer):
    quote_id = serializers.IntegerField()
    version_num = serializers.IntegerField()
    estado = serializers.CharField()
    fecha_emitido = serializers.DateTimeField(required=False, allow_null=True)
    fecha_aprobado = serializers.DateTimeField(required=False, allow_null=True)
    fecha_rechazado = serializers.DateTimeField(required=False, allow_null=True)
    rechazo_comentario = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    anulacion_motivo = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    fecha_anulado = serializers.DateTimeField(required=False, allow_null=True)
    anulado_por_nombre = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2)
    iva_21 = serializers.DecimalField(max_digits=12, decimal_places=2)
    total = serializers.DecimalField(max_digits=12, decimal_places=2)
    pdf_url = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    is_current = serializers.BooleanField(required=False)


class QuoteDetailSerializer(serializers.Serializer):
    technical = serializers.JSONField(required=False, allow_null=True)
    ingreso_id = serializers.IntegerField()
    quote_id = serializers.IntegerField()
    current_quote_id = serializers.IntegerField(required=False)
    version_num = serializers.IntegerField(required=False)
    current_version_num = serializers.IntegerField(required=False)
    origen_quote_id = serializers.IntegerField(required=False, allow_null=True)
    estado = serializers.CharField()
    moneda = serializers.CharField()
    autorizado_por = serializers.CharField(allow_blank=True, allow_null=True, required=False)
    forma_pago = serializers.CharField(allow_blank=True, allow_null=True, required=False)
    plazo_entrega_txt = serializers.CharField(allow_blank=True, allow_null=True, required=False)
    garantia_txt = serializers.CharField(allow_blank=True, allow_null=True, required=False)
    mant_oferta_txt = serializers.CharField(allow_blank=True, allow_null=True, required=False)
    fecha_emitido = serializers.DateTimeField(required=False, allow_null=True)
    fecha_aprobado = serializers.DateTimeField(required=False, allow_null=True)
    fecha_rechazado = serializers.DateTimeField(required=False, allow_null=True)
    rechazo_comentario = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    anulacion_motivo = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    fecha_anulado = serializers.DateTimeField(required=False, allow_null=True)
    anulado_por_nombre = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    is_current = serializers.BooleanField(required=False)
    is_editable = serializers.BooleanField(required=False)
    can_reject = serializers.BooleanField(required=False)
    can_create_new_version = serializers.BooleanField(required=False)
    can_revert_rejection = serializers.BooleanField(required=False)
    items = QuoteItemSerializer(many=True)
    versions = QuoteVersionSummarySerializer(many=True, required=False)
    stock_advertencias = serializers.ListField(child=serializers.CharField(), required=False)
    stock_operaciones = serializers.JSONField(required=False)
    pdf_url = serializers.CharField(required=False, allow_blank=True)
    
    tot_repuestos = serializers.DecimalField(max_digits=12, decimal_places=2)
    mano_obra = serializers.DecimalField(max_digits=12, decimal_places=2)
    tot_trabajos = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2)
    iva_21 = serializers.DecimalField(max_digits=12, decimal_places=2)
    total = serializers.DecimalField(max_digits=12, decimal_places=2)
