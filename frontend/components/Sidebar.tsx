"use client";

import React from 'react';
import Link from 'next/link';
import {
  LayoutDashboard,
  ShieldCheck,
  Activity,
  Settings,
  Database,
  Search,
  MessageSquare,
  AlertTriangle,
  Link2,
  TrendingUp,
  Clock,
  Briefcase,
  Coins,
  Zap
} from 'lucide-react';

const MENU_GROUPS = [
  {
    name: "Command Center",
    items: [
      { name: "Control Tower", href: "/", icon: <LayoutDashboard size={16} /> },
      { name: "AI Copilot", href: "/copilot", icon: <MessageSquare size={16} /> },
    ]
  },
  {
    name: "Data Reliability",
    items: [
      { name: "Quality Center", href: "/quality-command-center", icon: <Zap size={16} /> },
      { name: "Lineage Explorer", href: "/lineage-explorer", icon: <Link2 size={16} /> },
      { name: "Drift Monitoring", href: "/drift-monitoring", icon: <TrendingUp size={16} /> },
      { name: "SLA Monitoring", href: "/sla-monitoring", icon: <Clock size={16} /> },
    ]
  },
  {
    name: "Operations",
    items: [
      { name: "Incident War Room", href: "/incident-war-room", icon: <AlertTriangle size={16} /> },
      { name: "Data Product Health", href: "/data-product-health", icon: <Briefcase size={16} /> },
      { name: "Streaming Health", href: "/streaming-health", icon: <Activity size={16} /> },
      { name: "Cost Optimization", href: "/cost-optimization", icon: <Coins size={16} /> },
    ]
  },
  {
    name: "Governance",
    items: [
      { name: "Governance Explorer", href: "/governance-explorer", icon: <Search size={16} /> },
      { name: "Settings", href: "/settings", icon: <Settings size={16} /> },
    ]
  }
];

export default function Sidebar() {
  return (
    <div className="w-64 bg-slate-900 h-screen text-slate-300 flex flex-col fixed left-0 top-0 overflow-y-auto">
      <div className="p-6 border-b border-slate-800">
        <h1 className="text-xl font-bold text-white flex items-center gap-2">
          <ShieldCheck className="text-blue-500" />
          TrustGrid
        </h1>
      </div>

      <nav className="flex-1 p-4 space-y-8">
        {MENU_GROUPS.map((group) => (
          <div key={group.name}>
            <h2 className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-4 px-2">
              {group.name}
            </h2>
            <div className="space-y-1">
              {group.items.map((item) => (
                <Link
                  key={item.name}
                  href={item.href}
                  className="flex items-center gap-3 px-3 py-2 rounded-md hover:bg-slate-800 hover:text-white transition-colors"
                >
                  {item.icon}
                  <span className="text-sm">{item.name}</span>
                </Link>
              ))}
            </div>
          </div>
        ))}
      </nav>

      <div className="p-4 border-t border-slate-800 text-xs text-slate-500 text-center">
        v1.0.0 — Enterprise Reliability
      </div>
    </div>
  );
}
