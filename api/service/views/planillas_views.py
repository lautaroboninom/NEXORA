"""Conversión de XLS antiguo para las cargas de equipos y partidas."""

from django.core.files.uploadhandler import MemoryFileUploadHandler, StopUpload
from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from ..permissions import user_has_permission
from ..planillas import MAX_XLS_BYTES, PlanillaXlsError, leer_planilla_xls


CONTEXT_PERMISSIONS = {
    "alta_equipos": "action.devices_preventivos.create_own",
    "partidas": "action.delivery_order.assign_articles",
}


class PlanillaMemoryUploadHandler(MemoryFileUploadHandler):
    """Evita archivos temporales y acota en memoria el total de la carga."""

    def __init__(self, request):
        super().__init__(request)
        self.total_bytes = 0

    def handle_raw_input(self, input_data, META, content_length, boundary, encoding=None):
        self.activated = True

    def receive_data_chunk(self, raw_data, start):
        self.total_bytes += len(raw_data)
        if self.total_bytes > MAX_XLS_BYTES:
            self.request._planilla_xls_excedida = True
            raise StopUpload(connection_reset=True)
        return super().receive_data_chunk(raw_data, start)


class PlanillaXlsLeerView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def initialize_request(self, request, *args, **kwargs):
        request.upload_handlers = [PlanillaMemoryUploadHandler(request)]
        return super().initialize_request(request, *args, **kwargs)

    def post(self, request):
        # Rechazar cargas manifiestamente excedidas sin comenzar el multipart;
        # el handler también acota los archivos cuando no hay longitud fiable.
        try:
            content_length = int(request.META.get("CONTENT_LENGTH") or 0)
        except (TypeError, ValueError):
            content_length = 0
        if content_length > MAX_XLS_BYTES + 64 * 1024:
            return Response({"detail": "El archivo supera el máximo de 5 MiB."}, status=413)
        data = request.data
        if getattr(request._request, "_planilla_xls_excedida", False):
            return Response({"detail": "El archivo supera el máximo de 5 MiB."}, status=413)
        contexto = data.get("contexto")
        if contexto not in CONTEXT_PERMISSIONS:
            return Response({"detail": "El contexto debe ser alta_equipos o partidas."}, status=400)
        # Este endpoint siempre exige el permiso efectivo del contexto, incluso
        # cuando la bandera de transición de permisos está desactivada.
        if not user_has_permission(request, CONTEXT_PERMISSIONS[contexto]):
            raise PermissionDenied("No autorizado para leer planillas en este contexto.")

        files = [file for _, values in request.FILES.lists() for file in values]
        file = request.FILES.get("file")
        if file is None or len(files) != 1:
            return Response({"detail": "Seleccione un único archivo XLS."}, status=400)
        if not file.name.lower().endswith(".xls"):
            return Response({"detail": "Solo se admiten archivos con extensión .xls."}, status=400)
        try:
            return Response({"filas": leer_planilla_xls(file.read(MAX_XLS_BYTES + 1))})
        except PlanillaXlsError as exc:
            return Response({"detail": str(exc)}, status=exc.status_code)
