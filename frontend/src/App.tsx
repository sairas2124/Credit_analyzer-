import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Header } from "./components/Header";
import { TierBNotice } from "./components/States";
import { ErrorBanner } from "./components/ErrorBanner";
import { AssessPage } from "./features/assess/AssessPage";
import { ReferralsPage } from "./features/referrals/ReferralsPage";
import { DashboardLayout } from "./features/dashboard/DashboardLayout";
import { Overview } from "./features/dashboard/Overview";
import { Dataset } from "./features/dashboard/Dataset";
import { Eda } from "./features/dashboard/Eda";
import { Performance } from "./features/dashboard/Performance";
import { Comparison } from "./features/dashboard/Comparison";
import { Calibration } from "./features/dashboard/Calibration";
import { Importance } from "./features/dashboard/Importance";
import { Individual } from "./features/dashboard/Individual";
import { Batch } from "./features/dashboard/Batch";
import { Policy } from "./features/dashboard/Policy";
import { Stability } from "./features/dashboard/Stability";
import { Portfolio } from "./features/dashboard/Portfolio";
import { Monitoring } from "./features/dashboard/Monitoring";
import { SessionProvider, useSession } from "./state/session";

// KistaSathi (Nepal rules-based analyzer) lives at /k/* with its own theme and login.
const KistaApp = lazy(() => import("./kista/KistaApp"));

function Shell() {
  const { info, infoError } = useSession();
  return (
    <>
      <Header />
      <main className="main">
        {infoError && <ErrorBanner error={infoError} />}
        {info && !info.tier_b_available && <TierBNotice />}
        <Routes>
          <Route path="/" element={<AssessPage />} />
          <Route path="/referrals" element={<ReferralsPage />} />
          <Route path="/dashboard" element={<DashboardLayout />}>
            <Route index element={<Navigate to="overview" replace />} />
            <Route path="overview" element={<Overview />} />
            <Route path="dataset" element={<Dataset />} />
            <Route path="eda" element={<Eda />} />
            <Route path="performance" element={<Performance />} />
            <Route path="comparison" element={<Comparison />} />
            <Route path="calibration" element={<Calibration />} />
            <Route path="importance" element={<Importance />} />
            <Route path="individual" element={<Individual />} />
            <Route path="batch" element={<Batch />} />
            <Route path="policy" element={<Policy />} />
            <Route path="stability" element={<Stability />} />
            <Route path="portfolio" element={<Portfolio />} />
            <Route path="monitoring" element={<Monitoring />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
      <footer className="footer">{info?.disclaimer}</footer>
    </>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/k/*" element={<Suspense fallback={null}><KistaApp /></Suspense>} />
        <Route path="*" element={<SessionProvider><Shell /></SessionProvider>} />
      </Routes>
    </BrowserRouter>
  );
}
