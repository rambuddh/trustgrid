export default function QualityCenter() {
  return (
    <div className="space-y-8">
      <header>
        <h2 className="text-3xl font-bold tracking-tight">Quality Command Center</h2>
        <p className="text-slate-500 mt-1">Real-time cross-table reliability and validation status.</p>
      </header>

      <div className="grid grid-cols-1 md:grid-cols-4 gap-6">
        {[
          { label: "Global Health", value: "98.2%", color: "text-green-600" },
          { label: "Active Monitors", value: "1,240", color: "text-blue-600" },
          { label: "Open Incidents", value: "14", color: "text-amber-600" },
          { label: "Remediated Today", value: "5", color: "text-indigo-600" },
        ].map((kpi) => (
          <div key={kpi.label} className="p-6 bg-white rounded-xl shadow-sm border border-slate-200">
            <div className="text-xs font-semibold text-slate-400 uppercase">{kpi.label}</div>
            <div className={`text-2xl font-bold mt-1 ${kpi.color}`}>{kpi.value}</div>
          </div>
        ))}
      </div>

      <div className="bg-white rounded-xl shadow-sm border border-slate-200 overflow-hidden">
        <div className="p-4 border-b bg-slate-50 font-bold text-sm">Table Reliability Snapshot</div>
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-slate-500 border-b">
            <tr>
              <th className="p-4 font-semibold">Table FQN</th>
              <th className="p-4 font-semibold">Layer</th>
              <th className="p-4 font-semibold">Checks</th>
              <th className="p-4 font-semibold">Pass Rate</th>
              <th className="p-4 font-semibold">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {[
              { fqn: "gold.sales.orders_daily", layer: "Gold", checks: 45, rate: "99.1%", status: "Healthy" },
              { fqn: "silver.marketing.leads_cleaned", layer: "Silver", checks: 12, rate: "85.0%", status: "Degraded" },
              { fqn: "bronze.erp.raw_transactions", layer: "Bronze", checks: 4, rate: "100%", status: "Healthy" },
            ].map((row) => (
              <tr key={row.fqn} className="hover:bg-slate-50 transition-colors">
                <td className="p-4 font-medium text-slate-900">{row.fqn}</td>
                <td className="p-4"><span className="bg-slate-100 px-2 py-1 rounded text-xs">{row.layer}</span></td>
                <td className="p-4">{row.checks}</td>
                <td className="p-4">{row.rate}</td>
                <td className="p-4 font-bold text-green-600">{row.status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
