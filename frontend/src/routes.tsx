import { Suspense, lazy } from 'react';
import { Route, Routes } from 'react-router-dom';
import { RequireAuth } from './auth/RequireAuth';
import { RequireRole } from './auth/RequireRole';
import { Layout } from './components/Layout';
import { Spinner } from './components/Spinner';
import Login from './pages/Login';
import NotFound from './pages/NotFound';

// Later steps register their routes here (and their entry in components/Nav.tsx); owner-only ones sit inside
// <RequireRole role="owner">. Nothing is registered for a section that does not exist yet.
const Dashboard = lazy(() => import('./pages/Dashboard'));
const AccountPage = lazy(() => import('./pages/account/AccountPage'));
const OrdersList = lazy(() => import('./pages/orders/OrdersList'));
const OrderForm = lazy(() => import('./pages/orders/OrderForm'));
const OrderDetail = lazy(() => import('./pages/orders/OrderDetail'));
const EstimatesList = lazy(() => import('./pages/estimates/EstimatesList'));
const Estimator = lazy(() => import('./pages/estimates/Estimator'));
const EstimateDetail = lazy(() => import('./pages/estimates/EstimateDetail'));
const Quotation = lazy(() => import('./pages/estimates/Quotation'));
const CustomersList = lazy(() => import('./pages/customers/CustomersList'));
const CustomerDetail = lazy(() => import('./pages/customers/CustomerDetail'));
const Statement = lazy(() => import('./pages/customers/Statement'));
const PaymentsPage = lazy(() => import('./pages/payments/PaymentsPage'));
const ReportsPage = lazy(() => import('./pages/reports/ReportsPage'));
const ReportPrint = lazy(() => import('./pages/reports/ReportPrint'));
const ScrapPage = lazy(() => import('./pages/scrap/ScrapPage'));
const SettingsPage = lazy(() => import('./pages/settings/SettingsPage'));
const BackupsPage = lazy(() => import('./pages/admin/BackupsPage'));
const AuditPage = lazy(() => import('./pages/admin/AuditPage'));
const FinancePage = lazy(() => import('./pages/finance/FinancePage'));
const InventoryPage = lazy(() => import('./pages/inventory/InventoryPage'));
const ExpensesPage = lazy(() => import('./pages/expenses/ExpensesPage'));
const SuppliersList = lazy(() => import('./pages/suppliers/SuppliersList'));
const SupplierDetail = lazy(() => import('./pages/suppliers/SupplierDetail'));
const WorkersList = lazy(() => import('./pages/workers/WorkersList'));
const WorkerDetail = lazy(() => import('./pages/workers/WorkerDetail'));
const SalaryPeriodPage = lazy(() => import('./pages/workers/SalaryPeriodPage'));
const DrawingsPage = lazy(() => import('./pages/drawings/DrawingsPage'));

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<RequireAuth />}>
        {/* print views live outside the layout: no navigation, header or session bar on the page */}
        <Route
          path="print/quote/:id"
          element={
            <Suspense fallback={<Spinner />}>
              <Quotation />
            </Suspense>
          }
        />
        <Route
          path="print/statement/:id"
          element={
            <Suspense fallback={<Spinner />}>
              <Statement />
            </Suspense>
          }
        />
        <Route
          path="print/report"
          element={
            <RequireRole role="owner">
              <Suspense fallback={<Spinner />}>
                <ReportPrint />
              </Suspense>
            </RequireRole>
          }
        />
        <Route element={<Layout />}>
          <Route index element={<Dashboard />} />
          <Route path="orders" element={<OrdersList />} />
          <Route path="orders/new" element={<OrderForm />} />
          <Route path="orders/:id" element={<OrderDetail />} />
          <Route path="orders/:id/edit" element={<OrderForm />} />
          <Route path="estimates" element={<EstimatesList />} />
          <Route path="estimates/new" element={<Estimator />} />
          <Route path="estimates/:id" element={<EstimateDetail />} />
          <Route path="customers" element={<CustomersList />} />
          <Route path="customers/:id" element={<CustomerDetail />} />
          <Route path="payments" element={<PaymentsPage />} />
          <Route
            path="reports"
            element={
              <RequireRole role="owner">
                <ReportsPage />
              </RequireRole>
            }
          />
          <Route path="inventory" element={<InventoryPage />} />
          <Route
            path="finance"
            element={
              <RequireRole role="owner">
                <FinancePage />
              </RequireRole>
            }
          />
          <Route path="expenses" element={<ExpensesPage />} />
          <Route
            path="suppliers"
            element={
              <RequireRole role="owner">
                <SuppliersList />
              </RequireRole>
            }
          />
          <Route
            path="suppliers/:id"
            element={
              <RequireRole role="owner">
                <SupplierDetail />
              </RequireRole>
            }
          />
          <Route
            path="workers"
            element={
              <RequireRole role="owner">
                <WorkersList />
              </RequireRole>
            }
          />
          <Route
            path="workers/:id"
            element={
              <RequireRole role="owner">
                <WorkerDetail />
              </RequireRole>
            }
          />
          <Route
            path="salary/:id"
            element={
              <RequireRole role="owner">
                <SalaryPeriodPage />
              </RequireRole>
            }
          />
          <Route
            path="drawings"
            element={
              <RequireRole role="owner">
                <DrawingsPage />
              </RequireRole>
            }
          />
          <Route
            path="scrap"
            element={
              <RequireRole role="owner">
                <ScrapPage />
              </RequireRole>
            }
          />

          <Route
            path="settings"
            element={
              <RequireRole role="owner">
                <SettingsPage />
              </RequireRole>
            }
          />
          <Route
            path="backups"
            element={
              <RequireRole role="owner">
                <BackupsPage />
              </RequireRole>
            }
          />
          <Route
            path="audit"
            element={
              <RequireRole role="owner">
                <AuditPage />
              </RequireRole>
            }
          />
          <Route path="account" element={<AccountPage />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Route>
    </Routes>
  );
}
