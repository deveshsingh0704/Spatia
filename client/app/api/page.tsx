"use client";

import React, { useState, useEffect } from "react";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { LeftSidebar } from "@/components/LeftSidebar";
import { DeveloperApiSection } from "@/components/DeveloperApiSection";
import { INITIAL_BENCHMARK_DATA } from "@/data/benchmarkData";
import { BenchmarkData } from "@/types/benchmark";
import { apiUrl } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";

export default function ApiPage() {
  const { isAuthenticated, fetchWithAuth } = useAuth();
  const [data, setData] = useState<BenchmarkData>(INITIAL_BENCHMARK_DATA);

  useEffect(() => {
    if (!isAuthenticated) return;

    async function syncBackendData() {
      try {
        const res = await fetchWithAuth(apiUrl("/api/benchmark"));
        if (res.ok) {
          const remoteData: BenchmarkData = await res.json();
          setData(remoteData);
        }
      } catch (e) {
        console.warn("Could not connect to FastAPI server:", e);
      }
    }

    syncBackendData();
    const interval = setInterval(syncBackendData, 15000);
    return () => clearInterval(interval);
  }, [isAuthenticated, fetchWithAuth]);

  return (
    <ProtectedRoute>
      <div className="min-h-screen text-[var(--foreground)] flex font-sans">
        <LeftSidebar activeTab="api" />
        <main className="flex-1 pl-20 sm:pl-[88px] w-full min-h-screen">
          <div className="max-w-[1440px] mx-auto px-6 py-6">
            <DeveloperApiSection system={data.system} />
          </div>
        </main>
      </div>
    </ProtectedRoute>
  );
}
