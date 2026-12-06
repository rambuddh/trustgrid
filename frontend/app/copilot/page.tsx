import AICopilot from '../../components/AICopilot';

export default function CopilotPage() {
  return (
    <div className="h-[calc(100vh-100px)] flex flex-col">
      <header className="mb-6">
        <h2 className="text-3xl font-bold tracking-tight">AI Copilot</h2>
        <p className="text-slate-500 mt-1">Autonomous data reliability orchestration through natural language.</p>
      </header>
      <div className="flex-1 min-h-0">
        <AICopilot />
      </div>
    </div>
  );
}
