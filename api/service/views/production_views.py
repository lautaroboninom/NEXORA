"""API de órdenes de producción MoviVac."""

from django.db import transaction
from django.utils.decorators import method_decorator
from rest_framework import permissions, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import production_orders
from ..bejerman_sdk import BejermanSdkError
from ..permissions import user_has_permission


def _require(user, code):
    if not user_has_permission(user, code):
        raise PermissionDenied("No tenés permiso para esta operación de producción.")


def _unavailable():
    return Response(
        {"detail": "No se pudo consultar Bejerman. Volvé a intentar la consulta antes de reservar o confirmar."},
        status=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


class ProductionCatalogView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        _require(request.user, "page.production")
        return Response(production_orders.public_catalog())


@method_decorator(transaction.non_atomic_requests, name="dispatch")
class ProductionPreflightView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        _require(request.user, "page.production")
        try:
            result = production_orders.preflight(request.data, request.user.id)
        except BejermanSdkError:
            return _unavailable()
        return Response(result)


@method_decorator(transaction.non_atomic_requests, name="dispatch")
class ProductionOrdersView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        _require(request.user, "page.production")
        return Response(production_orders.list_orders())

    def post(self, request):
        _require(request.user, "action.production.create")
        try:
            result = production_orders.create_order(request.data, request.user.id)
        except BejermanSdkError:
            return _unavailable()
        return Response(result, status=status.HTTP_201_CREATED)


class ProductionOrderDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, order_id):
        _require(request.user, "page.production")
        return Response(production_orders.get_order(order_id))


@method_decorator(transaction.non_atomic_requests, name="dispatch")
class ProductionOrderConfirmView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, order_id):
        _require(request.user, "action.production.confirm")
        try:
            result = production_orders.confirm_order(order_id, request.user.id, series=request.data.get("series"))
        except BejermanSdkError:
            return _unavailable()
        return Response(result)


class ProductionOrderCancelView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, order_id):
        _require(request.user, "action.production.cancel")
        return Response(production_orders.cancel_order(order_id))
