from django.db import transaction
from rest_framework import permissions
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import repuestos_unidades
from .. import technical_interventions as technical
from ..technical_catalog_notifications import notify_catalog_request_created, notify_catalog_request_resolved
from .helpers import q, exec_void, exec_returning


def require_manager(request):
    if not technical.can_manage(request.user):
        raise PermissionDenied("Se requiere permiso para administrar presupuestos.")


def _resolved_quantity(row, data, unit):
    """Cantidad que la solicitud agrega a la orden, en la unidad del stock del repuesto elegido.

    El jefe puede indicarla al resolver; si no, se usa la de la solicitud. Una cantidad en
    unidades no dice cuántos centímetros lleva un repuesto que se mide por largo, ni al revés:
    en ese caso hay que indicarla."""
    if data.get('cantidad') not in (None, ''):
        amount = technical.decimal_value(data.get('cantidad'),'Cantidad',positive=True)
        loaded = str(data.get('unidad') or repuestos_unidades.unidad_de_carga(unit)).strip().lower()
        prefix = ''
    else:
        amount = row['cantidad']
        loaded = row.get('unidad') or repuestos_unidades.UNIDAD
        asked = repuestos_unidades.formato(amount)
        asked += ' cm' if loaded==repuestos_unidades.CENTIMETRO else (' unidad' if amount==1 else ' unidades')
        prefix = f"La solicitud pide {asked}. "
    try:
        quantity = repuestos_unidades.a_stock(amount,loaded,unit)
    except ValueError as exc:
        raise ValidationError(str(exc)) from None
    if quantity is None:
        if repuestos_unidades.normalizar(unit)==repuestos_unidades.METRO:
            raise ValidationError(prefix + "Este repuesto se mide por largo: indicá los centímetros para la orden.")
        raise ValidationError(prefix + "Este repuesto se cuenta por unidades: indicá la cantidad para la orden.")
    return quantity


class TechnicalInterventionView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, ingreso_id):
        return Response(technical.detail(ingreso_id,request.user))

    def patch(self, request, ingreso_id):
        return Response(technical.save(ingreso_id,request.user,request.data))


class TechnicalSubmitView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, ingreso_id):
        return Response(technical.submit(ingreso_id,request.user,request.data.get('revision')))


class TechnicalPartsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, ingreso_id):
        ingreso = technical.ingreso_data(ingreso_id,request.user)
        if request.query_params.get('todos')=='1':
            # El catálogo completo, para filtrarlo en pantalla mientras se escribe.
            return Response(technical.catalog_parts(ingreso,limit=None))
        return Response(technical.catalog_parts(ingreso,request.query_params.get('q',''),
                                                similar=request.query_params.get('parecidos')=='1'))


class TechnicalInterventionWorksView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, ingreso_id):
        return Response(technical.work_catalog(technical.ingreso_data(ingreso_id,request.user)))


class TechnicalWorkCatalogView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from .repuestos_views import _parse_equipo_lines
        if not technical.can_manage(request.user) and not technical.user_has_permission(request.user,'action.ingreso.edit_diagnosis'):
            raise PermissionDenied()
        if technical.can_manage(request.user) and request.query_params.get('todos')=='1':
            rows = q("SELECT id,nombre,activo,equipos FROM technical_work_catalog ORDER BY nombre") or []
            return Response([dict(row,equipos=_parse_equipo_lines(row['equipos'])) for row in rows])
        return Response(q("SELECT id,nombre,activo FROM technical_work_catalog WHERE activo ORDER BY nombre"))

    def post(self, request):
        require_manager(request)
        name = str(request.data.get('nombre','')).strip()
        if not name or len(name)>250:
            raise ValidationError("Ingresá un nombre de hasta 250 caracteres.")
        existing = q("SELECT id FROM technical_work_catalog WHERE LOWER(BTRIM(nombre))=LOWER(%s)",[name],one=True)
        if existing:
            raise ValidationError("El trabajo ya existe en el catálogo.")
        ident = exec_returning("INSERT INTO technical_work_catalog(nombre) VALUES (%s) RETURNING id",[name])
        return Response(dict(id=ident,nombre=name,activo=True),status=201)


class TechnicalWorkCatalogDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self,request,item_id):
        require_manager(request)
        if 'equipos' in request.data:
            # El jefe corrige los equipos que se asociaron al usar el trabajo.
            lines = request.data['equipos']
            if not isinstance(lines,list) or len(lines)>1000 or not all(isinstance(line,str) and len(line.strip())<=300 for line in lines):
                raise ValidationError("Indicá los equipos asociados como una lista de textos.")
            exec_void("UPDATE technical_work_catalog SET equipos=%s WHERE id=%s",['\n'.join(filter(None,(line.strip() for line in lines))),item_id])
            return Response({'ok':True})
        if not isinstance(request.data.get('activo'),bool):
            raise ValidationError("Indicá si el trabajo está activo.")
        exec_void("UPDATE technical_work_catalog SET activo=%s WHERE id=%s",[request.data['activo'],item_id])
        return Response({'ok':True})


class TechnicalRatesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self,request):
        require_manager(request)
        rates = q(technical.RATE_SELECT + """ ORDER BY COALESCE(r.tipo_equipo,LOWER(m.tipo_equipo),''),
                  COALESCE(LOWER(r.marca),LOWER(b.nombre),''),COALESCE(m.nombre,''),COALESCE(r.variante,'')""") or []
        for rate in rates:
            rate['alcance'] = technical.rate_scope_label(rate)
        return Response(dict(tarifas=rates,
            precios_trabajos=q("SELECT id,nombre,precio,activo FROM technical_work_catalog ORDER BY nombre"),
            configuracion=q("SELECT diagnostico_limpieza FROM technical_billing_config WHERE id=1",one=True),
            tipos_equipo=q("SELECT nombre FROM catalogo_tipos_equipo WHERE activo ORDER BY nombre"),
            marcas=q("SELECT nombre FROM marcas ORDER BY nombre"),
            modelos=q("""SELECT m.id,m.nombre,COALESCE(b.nombre,'') AS marca,COALESCE(m.tipo_equipo,'') AS tipo_equipo
                         FROM models m LEFT JOIN marcas b ON b.id=m.marca_id ORDER BY b.nombre,m.nombre"""),
            variantes=q("""SELECT DISTINCT model_id AS modelo_id,BTRIM(variante) AS variante FROM (
                             SELECT id AS model_id,variante FROM models UNION ALL SELECT model_id,variante FROM devices) v
                           WHERE model_id IS NOT NULL AND NULLIF(BTRIM(variante),'') IS NOT NULL ORDER BY 1,2""")))

    def put(self,request):
        require_manager(request)
        data = request.data
        with transaction.atomic():
            technical._audit(request.user,0)
            if 'trabajo_id' in data:
                work_id = technical.catalog_identifier(data['trabajo_id'])
                if not q('SELECT id FROM technical_work_catalog WHERE id=%s',[work_id],one=True):
                    raise ValidationError('El trabajo no existe en el catálogo.')
                # Sin importe, el trabajo no tiene precio y se completa en cada presupuesto que lo cobre.
                value = data.get('precio')
                if value in (None,''):
                    value = None
                else:
                    value = technical.decimal_value(value,'Precio del trabajo')
                    if value == 0:
                        raise ValidationError('El precio del trabajo debe ser mayor que cero. Dejalo vacío si no tiene precio fijo.')
                exec_void('UPDATE technical_work_catalog SET precio=%s WHERE id=%s',[value,work_id])
            if 'diagnostico_limpieza' in data:
                value = technical.decimal_value(data['diagnostico_limpieza'],'Diagnóstico y limpieza')
                exec_void("UPDATE technical_billing_config SET diagnostico_limpieza=%s WHERE id=1",[value])
            if 'eliminar_tarifa_id' in data:
                exec_void('DELETE FROM technical_labor_rates WHERE id=%s',[technical.catalog_identifier(data['eliminar_tarifa_id'])])
            if 'primera_hora' in data:
                scope = technical.rate_scope(data)
                first = technical.decimal_value(data.get('primera_hora'),'Primera hora')
                following = technical.decimal_value(data.get('hora_adicional'),'Hora adicional')
                third_raw = data.get('hora_desde_septima')
                third = technical.decimal_value(third_raw,'Hora desde la séptima') if third_raw not in (None,'') else None
                rate_id = technical.catalog_identifier(data['id']) if data.get('id') not in (None,'') else None
                technical.save_rate(scope,first,following,third,rate_id,keep_third='hora_desde_septima' not in data)
        return self.get(request)


class TechnicalLaborReviewView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self,request,ingreso_id):
        require_manager(request)
        technical.revise_labor(ingreso_id,request.user,request.data)
        from .quotes_views import _quote_response
        return _quote_response(request,ingreso_id)


class TechnicalCatalogRequestsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self,request):
        require_manager(request)
        technical.close_orphan_requests()
        rows = q("""SELECT r.*,COALESCE(u.nombre,'') AS solicitante_nombre
                    FROM technical_catalog_requests r LEFT JOIN users u ON u.id=r.created_by
                    ORDER BY (r.estado='pendiente') DESC,r.id DESC LIMIT 500""") or []
        for row in rows:
            if row['estado']=='pendiente':
                # El equipo de la orden, con el formato del catálogo, precarga el alta del repuesto.
                row['equipo'] = technical._equipment_line(technical.ingreso_data(row['ingreso_id']))
        return Response(rows)

    def post(self,request):
        data = request.data
        ingreso_id = technical.catalog_identifier(data.get('ingreso_id'))
        with transaction.atomic():
            technical.ingreso_data(ingreso_id,request.user,write=True,lock=True)
            technical._ensure(ingreso_id)
            technical._audit(request.user,ingreso_id)
            kind = data.get('tipo')
            name = str(data.get('nombre','')).strip()
            if kind not in ('trabajo','repuesto') or not name or len(name)>250:
                raise ValidationError("Indicá el tipo de artículo y un nombre de hasta 250 caracteres.")
            existing = q("""SELECT id FROM technical_catalog_requests WHERE ingreso_id=%s AND tipo=%s
                         AND LOWER(nombre)=LOWER(%s) AND estado='pendiente'""",[ingreso_id,kind,name],one=True)
            if existing:
                notify_catalog_request_created(existing['id'])
                return Response(existing)
            quantity = technical.decimal_value(data.get('cantidad',1),'Cantidad',positive=True)
            # Un repuesto se pide por unidades o, si se mide por largo, en centímetros enteros.
            unit = str(data.get('unidad') or repuestos_unidades.UNIDAD).strip().lower() if kind=='repuesto' else repuestos_unidades.UNIDAD
            if unit not in repuestos_unidades.UNIDADES_SOLICITUD:
                raise ValidationError("Indicá si el repuesto se pide por unidades o por centímetros de largo.")
            if unit==repuestos_unidades.CENTIMETRO and quantity != quantity.to_integral_value():
                raise ValidationError("Indicá el largo en centímetros enteros.")
            ident = exec_returning("""INSERT INTO technical_catalog_requests(ingreso_id,tipo,nombre,cantidad,unidad,observaciones,created_by)
                  VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id""",[ingreso_id,kind,name,
                  1 if kind=='trabajo' else quantity,unit,str(data.get('observaciones','')).strip()[:2000],request.user.id])
            exec_void("UPDATE technical_interventions SET revision=revision+1,scope_revision=scope_revision+1 WHERE ingreso_id=%s",[ingreso_id])
            notify_catalog_request_created(ident)
        return Response({'id':ident},status=201)


class TechnicalCatalogRequestDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self,request,request_id):
        require_manager(request)
        with transaction.atomic():
            row = q("SELECT * FROM technical_catalog_requests WHERE id=%s",[request_id],one=True)
            if not row:
                raise NotFound("Solicitud inexistente.")
            # En una orden entregada no corresponde dar de alta nada: la solicitud se cierra sola.
            if request_id in technical.close_orphan_requests(row['ingreso_id']):
                return Response({'ok':True,'cerrada':True})
            ingreso = technical.ingreso_data(row['ingreso_id'],request.user,write=True,lock=True)
            row = q("SELECT * FROM technical_catalog_requests WHERE id=%s FOR UPDATE",[request_id],one=True)
            if row['estado']!='pendiente':
                notify_catalog_request_resolved(request_id)
                return Response({'ok':True})
            technical._audit(request.user,row['ingreso_id'])
            state = request.data.get('estado')
            if state not in ('aprobada','rechazada'):
                raise ValidationError("Estado de solicitud inválido.")
            catalog_id = request.data.get('catalog_id')
            response = str(request.data.get('respuesta','')).strip()[:2000]
            if state=='aprobada':
                create_work = request.data.get('crear_trabajo',False)
                if not isinstance(create_work,bool) or (create_work and row['tipo']!='trabajo'):
                    raise ValidationError("Solo se puede crear un trabajo desde esta solicitud.")
                if create_work:
                    work_name = str(request.data.get('nombre_trabajo') or row['nombre']).strip()
                    if not work_name or len(work_name)>250:
                        raise ValidationError("Ingresá un nombre de trabajo de hasta 250 caracteres.")
                    existing = q("SELECT id FROM technical_work_catalog WHERE LOWER(BTRIM(nombre))=LOWER(%s)",[work_name],one=True)
                    catalog_id = existing['id'] if existing else exec_returning("""INSERT INTO technical_work_catalog(nombre)
                        VALUES (%s) ON CONFLICT DO NOTHING RETURNING id""",[work_name])
                    if catalog_id is None:
                        catalog_id = q("SELECT id FROM technical_work_catalog WHERE LOWER(BTRIM(nombre))=LOWER(%s)",[work_name],one=True)['id']
                catalog_id = technical.catalog_identifier(catalog_id)
                if row['tipo']=='trabajo':
                    item = q("SELECT id FROM technical_work_catalog WHERE id=%s AND activo",[catalog_id],one=True)
                else:
                    item = q("""SELECT id,COALESCE(unidad_medida,'unidad') AS unidad_medida
                                FROM catalogo_repuestos WHERE id=%s AND activo""",[catalog_id],one=True)
                if not item:
                    raise ValidationError("Seleccioná un artículo activo. Podés darlo de alta primero en el catálogo.")
                requested = _resolved_quantity(row,request.data,item['unidad_medida']) if row['tipo']=='repuesto' else 1
                column = 'trabajo_id' if row['tipo']=='trabajo' else 'repuesto_id'
                existing = q(f"SELECT id,cantidad_prevista,cantidad_realizada,observaciones FROM technical_intervention_items WHERE ingreso_id=%s AND {column}=%s ORDER BY id LIMIT 1 FOR UPDATE",[row['ingreso_id'],catalog_id],one=True)
                if existing:
                    notes = existing['observaciones'] or ''
                    requested_notes = row['observaciones'] or ''
                    if requested_notes and requested_notes not in notes.split('\n'):
                        notes = '\n'.join(filter(None,[notes,requested_notes]))
                    quantity = (max(existing['cantidad_prevista'],existing['cantidad_realizada']) + requested
                                if row['tipo']=='repuesto' else existing['cantidad_prevista'])
                    exec_void("UPDATE technical_intervention_items SET cantidad_prevista=%s,observaciones=%s WHERE id=%s",[quantity,notes,existing['id']])
                else:
                    exec_void("""INSERT INTO technical_intervention_items(ingreso_id,tipo,trabajo_id,repuesto_id,cantidad_prevista,observaciones)
                           VALUES (%s,%s,%s,%s,%s,%s)""",[row['ingreso_id'],row['tipo'],catalog_id if row['tipo']=='trabajo' else None,
                           catalog_id if row['tipo']=='repuesto' else None,requested,row['observaciones']])
                # El artículo queda asociado al equipo de la orden ya al aprobar, sin esperar el envío del técnico.
                technical.remember_equipment(ingreso)
            elif not response:
                raise ValidationError("Indicá el motivo del rechazo.")
            exec_void("""UPDATE technical_catalog_requests SET estado=%s,resolved_catalog_id=%s,respuesta=%s,
                      resolved_by=%s,resolved_at=now() WHERE id=%s""",[state,catalog_id if state=='aprobada' else None,response,request.user.id,request_id])
            exec_void("UPDATE technical_interventions SET revision=revision+1,scope_revision=scope_revision+1 WHERE ingreso_id=%s",[row['ingreso_id']])
            notify_catalog_request_resolved(request_id)
        return Response({'ok':True})
