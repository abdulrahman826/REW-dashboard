import { Suspense, lazy } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { RequireAuth } from './auth/RequireAuth';
import { Layout } from './components/Layout';
import { Spinner } from './components/Spinner';
import Login from './pages/Login';
import NotFound from './pages/NotFound';

// Later steps register their routes here (and their entry in components/Nav.tsx); owner-only ones sit inside
// <RequireRole role="owner">. Nothing is registered for a section that does not exist yet.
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
        <Route element={<Layout />}>
          <Route index element={<Navigate to="/account" replace />} />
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
          <Route path="account" element={<AccountPage />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Route>
    </Routes>
  );
}
