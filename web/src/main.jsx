import React from "react";
import ReactDOM from "react-dom/client";
import { createBrowserRouter, Navigate, RouterProvider, useParams } from "react-router-dom";
import { AuthProvider, useAuth } from "./context/AuthContext";
import ErrorBoundary from "./components/ErrorBoundary";

import "./index.css";
import App from "./App";
import Login from "./pages/Login";
import Forbidden from "./pages/Forbidden.jsx";
import Tecnico from "./pages/Tecnico";
import Presupuestados from "./pages/Presupuestados.jsx";
import PendientesPresupuesto from "./pages/PendientesPresupuesto.jsx";
import AdminListos from "./pages/AdminListos";
import GeneralPorCliente from "./pages/GeneralPorCliente";
import Usuarios from "./pages/Usuarios";
import NuevoIngreso from "./pages/NuevoIngreso";
import CatalogoClientes from "./pages/CatalogoClientes";
import CatalogoMarcas from "./pages/CatalogoMarcas";
import CatalogoProveedores from "./pages/CatalogoProveedores";
import TiposEquipo from "./pages/TiposEquipo.jsx";
import Accesorios from "./pages/Accesorios.jsx";
import Repuestos from "./pages/Repuestos.jsx";
import Produccion from "./pages/Produccion.jsx";
import ProtectedRoute from "./components/ProtectedRoute";
import PendientesGeneral from "./pages/PendientesGeneral.jsx";
import PendientesReparacion from "./pages/PendientesReparacion.jsx";
import ListosParaLiberar from "./pages/ListosParaLiberar.jsx";
import HistoricoIngresos from "./pages/HistoricoIngresos.jsx";
import ServiceSheet from "./pages/ServiceSheet";
import PendientesPorTecnico from "./pages/PendientesPorTecnico.jsx";
import WorkDashboard from "./pages/WorkDashboard.jsx";
import BuscarNS from "./pages/BuscarNS.jsx";
import BuscarAccesorio from "./pages/BuscarAccesorio.jsx";
import ForgotPassword from "./pages/ForgotPassword";
import ResetPassword from "./pages/ResetPassword";
import Depositos from "./pages/Depositos.jsx";
import Derivados from "./pages/Derivados.jsx";
import Metricas from "./pages/Metricas.jsx";
import MetricasActividadTecnicos from "./pages/MetricasActividadTecnicos.jsx";
import MetricasClientes from "./pages/MetricasClientes.jsx";
import MetricasFinanzas from "./pages/MetricasFinanzas.jsx";
import Garantias from "./pages/Garantias.jsx";
import Equipos from "./pages/Equipos.jsx";
import ProtocolosTest from "./pages/ProtocolosTest.jsx";
import BejermanSync from "./pages/BejermanSync.jsx";
import RecepcionDashboard from "./pages/RecepcionDashboard.jsx";
import DeliveryOrders from "./pages/DeliveryOrders.jsx";
import HojaDeRuta from "./pages/HojaDeRuta.jsx";
import Billing from "./pages/Billing.jsx";
import { can, canAny, PERMISSION_CODES } from "./lib/permissions";
import { installBackdropClickGuard } from "./lib/backdrop-click-guard.js";

// Ningún modal se cierra por soltar el click afuera del cuadro (ver backdrop-click-guard.js).
installBackdropClickGuard();

function NotFound() {
  return <div className="p-8 text-center text-gray-600">Página no encontrada</div>;
}

// La derivación se carga en un modal de la pestaña Derivaciones; la ruta vieja lleva ahí.
function DerivarIngresoRedirect() {
  const { id } = useParams();
  return <Navigate to={`/ingresos/${id}`} replace state={{ tab: "derivaciones" }} />;
}

function IndexRoute() {
  const { user } = useAuth();
  // El tablero pide `page.work_dashboard` en el backend. Decidirlo por otros permisos dejaba
  // una pantalla que cargaba con "No autorizado" a quien se lo hubieran bloqueado.
  const canUseDashboard = can(user, PERMISSION_CODES.PAGE_WORK_DASHBOARD);
  if (canUseDashboard) {
    return <WorkDashboard />;
  }
  if (canAny(user, [PERMISSION_CODES.PAGE_ROUTE_SHEET])) {
    return <Navigate to="/hoja-de-ruta" replace />;
  }
  if (canAny(user, [PERMISSION_CODES.PAGE_BEJERMAN_PURCHASE_ENTRIES])) {
    return <Navigate to="/ingresos/nuevo?tab=mercaderia" replace />;
  }
  if (can(user, PERMISSION_CODES.PAGE_PRODUCTION)) {
    return <Navigate to="/produccion/ordenes" replace />;
  }
  return <Forbidden />;
}

const router = createBrowserRouter([
  { path: "/login", element: <Login /> },
  { path: "/recuperar", element: <ForgotPassword /> },
  { path: "/403", element: <Forbidden /> },
  { path: "/restablecer", element: <ResetPassword /> },
  {
    path: "/",
    element: <App />,
    children: [
      {
        index: true,
        element: (
          <ProtectedRoute
            permissions={[
              PERMISSION_CODES.PAGE_WORK_DASHBOARD,
              PERMISSION_CODES.PAGE_HOME_SEARCH,
              PERMISSION_CODES.PAGE_RECEPCION,
              PERMISSION_CODES.PAGE_DELIVERY_ORDERS,
              PERMISSION_CODES.PAGE_ROUTE_SHEET,
              PERMISSION_CODES.PAGE_BILLING,
              PERMISSION_CODES.ACTION_INGRESO_CREATE,
              PERMISSION_CODES.PAGE_NEW_INGRESO,
              PERMISSION_CODES.PAGE_LIBERADOS,
              PERMISSION_CODES.PAGE_BEJERMAN_PURCHASE_ENTRIES,
              PERMISSION_CODES.PAGE_PRODUCTION,
            ]}
          >
            <IndexRoute />
          </ProtectedRoute>
        ),
      },
      {
        path: "recepcion",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_RECEPCION}>
            <RecepcionDashboard />
          </ProtectedRoute>
        ),
      },
      {
        path: "administracion/ordenes-entrega",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_DELIVERY_ORDERS}>
            <DeliveryOrders />
          </ProtectedRoute>
        ),
      },
      {
        path: "ordenes-entrega",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_DELIVERY_ORDERS}>
            <DeliveryOrders />
          </ProtectedRoute>
        ),
      },
      {
        path: "hoja-de-ruta",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_ROUTE_SHEET}>
            <HojaDeRuta />
          </ProtectedRoute>
        ),
      },
      {
        path: "cobranzas/facturacion",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_BILLING}>
            <Billing />
          </ProtectedRoute>
        ),
      },
      {
        path: "cobranzas/remitos",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_BILLING}>
            <Billing />
          </ProtectedRoute>
        ),
      },
      {
        path: "buscar-ns",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_HOME_SEARCH}>
            <BuscarNS />
          </ProtectedRoute>
        ),
      },
      {
        path: "buscar-accesorio",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_HOME_SEARCH}>
            <BuscarAccesorio />
          </ProtectedRoute>
        ),
      },
      {
        path: "tecnico",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_WORK_QUEUES}>
            <Tecnico />
          </ProtectedRoute>
        ),
      },
      {
        path: "pendientes",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_WORK_QUEUES}>
            <PendientesGeneral />
          </ProtectedRoute>
        ),
      },
      {
        path: "pendientes-por-tecnico",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_WORK_QUEUES}>
            <PendientesPorTecnico />
          </ProtectedRoute>
        ),
      },
      {
        path: "pendientes-presupuesto",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_BUDGET_QUEUES}>
            <PendientesPresupuesto />
          </ProtectedRoute>
        ),
      },
      {
        path: "presupuestados",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_BUDGET_QUEUES}>
            <Presupuestados />
          </ProtectedRoute>
        ),
      },
      {
        path: "pendientes-reparacion",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_WORK_QUEUES}>
            <PendientesReparacion />
          </ProtectedRoute>
        ),
      },
      {
        path: "listos-para-liberar",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_WORK_QUEUES}>
            <ListosParaLiberar />
          </ProtectedRoute>
        ),
      },
      // Las dos colas se llamaban "Aprobados" y "Reparados". Los nombres viejos
      // siguen vivos en favoritos y en links pegados por chat: quedan como
      // redirect, no como rutas duplicadas (que se desincronizarían).
      { path: "aprobados", element: <Navigate to="/pendientes-reparacion" replace /> },
      { path: "reparados", element: <Navigate to="/listos-para-liberar" replace /> },
      {
        path: "derivados",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_LOGISTICS}>
            <Derivados />
          </ProtectedRoute>
        ),
      },
      {
        path: "listos",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_LIBERADOS}>
            <AdminListos />
          </ProtectedRoute>
        ),
      },
      {
        // Stock de alquiler pasó a ser una opción de Stock / Depósitos. La ruta
        // vieja queda como redirect para no romper los enlaces guardados.
        path: "alquiler/stock",
        element: <Navigate to="/depositos?ubicacion_id=alquiler" replace />,
      },
      {
        path: "depositos",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_LOGISTICS}>
            <Depositos />
          </ProtectedRoute>
        ),
      },
      {
        path: "clientes",
        element: (
          <ProtectedRoute
            permissions={[
              PERMISSION_CODES.PAGE_GENERAL_CLIENTE,
              PERMISSION_CODES.PAGE_INGRESOS_HISTORY,
            ]}
          >
            <GeneralPorCliente />
          </ProtectedRoute>
        ),
      },
      {
        path: "ingresos/historico",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_INGRESOS_HISTORY}>
            <HistoricoIngresos />
          </ProtectedRoute>
        ),
      },
      {
        path: "ingresos",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_INGRESOS_HISTORY}>
            <HistoricoIngresos />
          </ProtectedRoute>
        ),
      },
      {
        path: "equipos",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_DEVICES_PREVENTIVOS}>
            <Equipos />
          </ProtectedRoute>
        ),
      },
      {
        path: "ingresos/nuevo",
        element: (
          <ProtectedRoute
            permissions={[
              PERMISSION_CODES.ACTION_INGRESO_CREATE,
              PERMISSION_CODES.PAGE_NEW_INGRESO,
              PERMISSION_CODES.PAGE_BEJERMAN_PURCHASE_ENTRIES,
            ]}
          >
            <NuevoIngreso />
          </ProtectedRoute>
        ),
      },
      {
        path: "metricas",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_METRICS}>
            <Metricas />
          </ProtectedRoute>
        ),
      },
      {
        path: "metricas/clientes",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_METRICS}>
            <MetricasClientes />
          </ProtectedRoute>
        ),
      },
      {
        path: "metricas/actividad-tecnicos",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_METRICS}>
            <MetricasActividadTecnicos />
          </ProtectedRoute>
        ),
      },
      {
        path: "metricas/finanzas",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_METRICS}>
            <MetricasFinanzas />
          </ProtectedRoute>
        ),
      },
      {
        path: "metricas/config",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_METRICS}>
            <Metricas />
          </ProtectedRoute>
        ),
      },
      {
        path: "bejerman",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_BEJERMAN_SYNC}>
            <BejermanSync />
          </ProtectedRoute>
        ),
      },
      {
        path: "bejerman/ingresos-mercaderia",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_BEJERMAN_PURCHASE_ENTRIES}>
            <Navigate to="/ingresos/nuevo?tab=mercaderia" replace />
          </ProtectedRoute>
        ),
      },
      {
        path: "garantias",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_WARRANTY}>
            <Garantias />
          </ProtectedRoute>
        ),
      },
      {
        path: "usuarios",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_USERS}>
            <Usuarios />
          </ProtectedRoute>
        ),
      },
      {
        path: "catalogo/clientes",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_CUSTOMER_CATALOG}>
            <CatalogoClientes />
          </ProtectedRoute>
        ),
      },
      {
        path: "catalogo/marcas",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_CATALOGS}>
            <CatalogoMarcas />
          </ProtectedRoute>
        ),
      },
      {
        path: "catalogo/tipos-equipo",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_CATALOGS}>
            <TiposEquipo />
          </ProtectedRoute>
        ),
      },
      {
        path: "catalogo/accesorios",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_CATALOGS}>
            <Accesorios />
          </ProtectedRoute>
        ),
      },
      {
        path: "catalogo/repuestos",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_SPARE_PARTS}>
            <Repuestos />
          </ProtectedRoute>
        ),
      },
      {
        path: "produccion/ordenes",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_PRODUCTION}>
            <Produccion />
          </ProtectedRoute>
        ),
      },
      {
        path: "catalogo/proveedores",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.PAGE_CATALOGS}>
            <CatalogoProveedores />
          </ProtectedRoute>
        ),
      },
      {
        path: "sistema/protocolos-test",
        element: (
          <ProtectedRoute permissions={PERMISSION_CODES.ACTION_TESTS_PROTOCOL_MANAGE}>
            <ProtocolosTest />
          </ProtectedRoute>
        ),
      },
      {
        path: "ingresos/:id",
        element: (
          <ProtectedRoute
            permissions={[
              PERMISSION_CODES.PAGE_INGRESOS_HISTORY,
              PERMISSION_CODES.PAGE_WORK_QUEUES,
              PERMISSION_CODES.PAGE_BUDGET_QUEUES,
              PERMISSION_CODES.PAGE_LOGISTICS,
              PERMISSION_CODES.PAGE_LIBERADOS,
              PERMISSION_CODES.PAGE_SERVICE_SHEET_PRINCIPAL,
              PERMISSION_CODES.ACTION_PRESUPUESTO_MANAGE,
              PERMISSION_CODES.ACTION_INGRESO_EDIT_BASICS,
              PERMISSION_CODES.ACTION_INGRESO_EDIT_DIAGNOSIS,
              PERMISSION_CODES.ACTION_INGRESO_EDIT_LOCATION,
              PERMISSION_CODES.ACTION_INGRESO_EDIT_DELIVERY,
              PERMISSION_CODES.ACTION_INGRESO_MANAGE_DERIVATIONS,
              PERMISSION_CODES.ACTION_INGRESO_REPAIR_TRANSITIONS,
              PERMISSION_CODES.ACTION_INGRESO_BAJA_ALTA,
            ]}
          >
            <ServiceSheet />
          </ProtectedRoute>
        ),
      },
      {
        path: "ingresos/:id/derivar",
        element: <DerivarIngresoRedirect />,
      },
    ],
  },
  { path: "*", element: <NotFound /> },
]);

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ErrorBoundary>
      <AuthProvider>
        <RouterProvider router={router} />
      </AuthProvider>
    </ErrorBoundary>
  </React.StrictMode>,
);

if (import.meta.env.PROD && import.meta.env.VITE_SW !== "1" && "serviceWorker" in navigator) {
  try {
    navigator.serviceWorker.getRegistrations?.().then((regs) => {
      regs?.forEach((r) => r.unregister().catch(() => {}));
    });
    if (window.caches && caches.keys) {
      caches.keys().then((keys) => keys.forEach((k) => caches.delete(k)));
    }
  } catch (_) {}
}

if (import.meta.env.VITE_SW === "1" && "serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}

