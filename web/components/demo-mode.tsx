"use client";
import { createContext, useContext } from "react";

const DemoMode = createContext(false);
export const DemoModeProvider = DemoMode.Provider;
// Presentation only. The console proxy and the API each enforce read-only access.
export const useDemoMode = () => useContext(DemoMode);
