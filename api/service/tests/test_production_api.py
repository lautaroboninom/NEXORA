from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIRequestFactory, force_authenticate

from service import production_orders as p
from service.views import production_views


class ProductionApiContractTests(SimpleTestCase):
    def test_confirm_forwards_physical_serials_and_returns_safe_detail(self):
        request = APIRequestFactory().post("/production/orders/7/confirm", {"series":["00-A1"]}, format="json")
        user = MagicMock(id=19, is_authenticated=True)
        force_authenticate(request, user=user)
        result = {"series":["00-A1"], "documentos":[{"tipo":"SAL", "numero":"81000007",
                  "estado":"confirmado", "fecha":None, "error":None}]}
        with patch.object(production_views, "_require"), \
             patch.object(production_views.production_orders, "confirm_order", return_value=result) as confirm:
            response = production_views.ProductionOrderConfirmView.as_view()(request, order_id=7)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.data,result)
        confirm.assert_called_once_with(7,19,series=["00-A1"])

    def test_plate_is_not_offered_or_directly_selectable(self):
        self.assertNotIn("1416018", [row["id"] for row in p.public_catalog()["productos"]])
        with self.assertRaises(ValidationError):
            p._selection({"producto_id":"1416018", "version_id":"1601801", "cantidad":1})

    def test_detail_exposes_serials_and_safe_document_metadata_only(self):
        order={"id":7, "product_code":"1101003", "version_code":"100302",
               "status":"confirmada", "quantity":1}
        docs=[{"kind":"SAL", "document_number":"81000007", "state":"confirmado",
               "confirmed_at":None, "last_error":None}]
        with patch.object(p,"_one",return_value=order), patch.object(p,"_order_data",return_value={}), \
             patch.object(p,"_rows",side_effect=[[],[{"serial":"00-A1"}],docs]):
            result=p.get_order(7)
        self.assertEqual(result["series"],["00-A1"])
        self.assertEqual(result["documentos"],[{"tipo":"SAL", "numero":"81000007",
                         "estado":"confirmado", "fecha":None, "error":None}])
        self.assertNotIn("request_payload",str(result))
        self.assertNotIn("evidence_payload",str(result))
