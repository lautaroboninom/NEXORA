from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import quote, unquote, urlparse

import fitz
from django.test import SimpleTestCase
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIRequestFactory, force_authenticate

from service.views.quotes_views import QuotePdfView


class QuotePdfDownloadTests(SimpleTestCase):
    """Pruebas de transporte del PDF, sin base de datos ni servicios externos."""

    def setUp(self):
        self.factory=APIRequestFactory()
        self.title='OS 00021-1 Centro Respiratorio del Sur · DEMO'
        with fitz.open() as document:
            document.new_page()
            document.set_metadata({'title':self.title})
            self.pdf=document.tobytes()
        self.selected={'id':11}
        for target,value in [
            ('require_roles',None),
            ('_ensure_current_quote',None),
            ('_get_current_quote_row',self.selected),
            ('_get_quote_row',self.selected),
            ('render_quote_pdf',('nombre-anterior.pdf',self.pdf)),
        ]:
            mocker=patch('service.views.quotes_views.'+target,return_value=value)
            setattr(self,target,mocker.start())
            self.addCleanup(mocker.stop)
        # El PDF guardado de la carga técnica se busca en la base, que estas pruebas no usan.
        mocker=patch('service.technical_interventions.available',return_value=False)
        mocker.start()
        self.addCleanup(mocker.stop)

    def get(self, *, filename=None, metadata=False, query='?quote_id=11', authenticated=True):
        request=self.factory.get('/api/quotes/21/pdf/'+query)
        if authenticated:
            force_authenticate(request,user=SimpleNamespace(is_authenticated=True,id=1,rol='jefe'))
        return QuotePdfView.as_view()(request,ingreso_id=21,filename=filename,metadata=metadata)

    def test_metadata_names_the_url_and_pins_the_selected_version(self):
        response=self.get(metadata=True)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.data['filename'],self.title+'.pdf')
        url=response.data['url']
        self.assertEqual(unquote(urlparse(url).path.split('/')[-1]),self.title+'.pdf')
        self.assertEqual(urlparse(url).query,'quote_id=11')
        self.render_quote_pdf.assert_called_once_with(21,quote_id=11)

    def test_named_and_legacy_routes_preserve_pdf_bytes_and_unicode(self):
        for filename in (None,self.title+'.pdf'):
            with self.subTest(filename=filename):
                response=self.get(filename=filename)
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.content,self.pdf)
                self.assertEqual(response['Content-Type'],'application/pdf')
                self.assertIn(quote(self.title+'.pdf'),response['Content-Disposition'])
                self.assertTrue(response['Content-Location'].endswith(quote(self.title+'.pdf')+'?quote_id=11'))

    def test_incorrect_url_filename_redirects_to_the_document_name(self):
        response=self.get(filename='pdf.pdf')
        self.assertEqual(response.status_code,302)
        self.assertTrue(response['Location'].endswith(quote(self.title+'.pdf')+'?quote_id=11'))

    def test_default_version_is_pinned_before_generating_the_file(self):
        response=self.get(metadata=True,query='')
        self.assertEqual(response.status_code,200)
        self._get_current_quote_row.assert_called_once_with(21)
        self.assertTrue(response.data['url'].endswith('?quote_id=11'))
        self.render_quote_pdf.assert_called_once_with(21,quote_id=11)

    def test_another_orders_quote_is_rejected_before_rendering(self):
        self._get_quote_row.return_value=None
        response=self.get(metadata=True)
        self.assertEqual(response.status_code,400)
        self.render_quote_pdf.assert_not_called()

    def test_both_new_routes_require_authentication_and_existing_roles(self):
        for options in ({'metadata':True},{'filename':self.title+'.pdf'}):
            with self.subTest(options=options):
                anonymous=self.get(authenticated=False,**options)
                self.assertIn(anonymous.status_code,(401,403))
                self.require_roles.side_effect=PermissionDenied('No autorizado.')
                denied=self.get(**options)
                self.assertEqual(denied.status_code,403)
                self.render_quote_pdf.assert_not_called()
