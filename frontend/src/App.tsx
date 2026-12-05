import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AdminOverviewPage } from "./apps/admin/AdminOverviewPage";
import { DriverDispatchPage } from "./apps/driver/DriverDispatchPage";
import { HospitalCaseDetailPage } from "./apps/hospital/HospitalCaseDetailPage";
import { HospitalTriagePage } from "./apps/hospital/HospitalTriagePage";
import { PatientHistoryPage } from "./apps/patient/PatientHistoryPage";
import { PatientHomePage } from "./apps/patient/PatientHomePage";
import { PatientProfilePage } from "./apps/patient/PatientProfilePage";
import { LoginPage } from "./pages/auth/LoginPage";
import { AuthProvider, roleHomePath, useAuth } from "./shared/auth/AuthContext";
import { ProtectedRoute } from "./shared/auth/ProtectedRoute";
import { WebSocketProvider } from "./shared/ws/WebSocketProvider";

function HomeRedirect() {
  const { user, loading } = useAuth();
  if (loading) {
    return null;
  }
  return <Navigate to={user ? roleHomePath(user.role) : "/login"} replace />;
}

export function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <WebSocketProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/hospital"
              element={
                <ProtectedRoute allowedRoles={["hospital"]}>
                  <HospitalTriagePage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/hospital/cases/:caseId"
              element={
                <ProtectedRoute allowedRoles={["hospital"]}>
                  <HospitalCaseDetailPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/patient"
              element={
                <ProtectedRoute allowedRoles={["patient"]}>
                  <PatientHomePage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/patient/history"
              element={
                <ProtectedRoute allowedRoles={["patient"]}>
                  <PatientHistoryPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/patient/profile"
              element={
                <ProtectedRoute allowedRoles={["patient"]}>
                  <PatientProfilePage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/driver/*"
              element={
                <ProtectedRoute allowedRoles={["driver"]}>
                  <DriverDispatchPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin/*"
              element={
                <ProtectedRoute allowedRoles={["admin"]}>
                  <AdminOverviewPage />
                </ProtectedRoute>
              }
            />
            <Route path="*" element={<HomeRedirect />} />
          </Routes>
        </WebSocketProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}
export default App;
