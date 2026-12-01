"use client";

import React from "react";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { LeftSidebar } from "@/components/LeftSidebar";
import { DesignGallery } from "@/components/DesignGallery";

export default function GalleryPage() {
  return (
    <ProtectedRoute>
      <div className="min-h-screen text-[var(--foreground)] flex font-sans">
        <LeftSidebar activeTab="gallery" />
        <main className="flex-1 pl-20 sm:pl-[88px] w-full min-h-screen">
          <div className="max-w-[1440px] mx-auto px-6 py-6">
            <DesignGallery />
          </div>
        </main>
      </div>
    </ProtectedRoute>
  );
}
