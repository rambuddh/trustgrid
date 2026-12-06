"use client";

import React, { useState } from 'react';
import { Send, Bot, User } from 'lucide-react';

export default function AICopilot() {
  const [messages, setMessages] = useState([
    { role: 'assistant', content: 'TrustGrid Copilot ready. I have analyzed your Unity Catalog metadata and found 3 tables with high drift risk. Would you like to review them?' }
  ]);
  const [input, setInput] = useState('');

  const sendMessage = () => {
    if (!input.trim()) return;
    setMessages([...messages, { role: 'user', content: input }]);
    setInput('');
    // Simulated AI response
    setTimeout(() => {
      setMessages(prev => [...prev, { role: 'assistant', content: 'Analyzing your request... I will perform a cross-table profile on the related schemas.' }]);
    }, 1000);
  };

  return (
    <div className="flex flex-col h-full border rounded-xl overflow-hidden bg-white shadow-xl max-w-4xl mx-auto">
      <div className="p-4 bg-slate-900 text-white flex items-center justify-between">
        <div className="flex items-center gap-2 font-bold">
          <Bot size={20} className="text-blue-400" />
          Autonomous Assistant
        </div>
        <div className="text-xs text-slate-400 bg-slate-800 px-2 py-1 rounded">Online</div>
      </div>
      <div className="flex-1 p-6 overflow-y-auto space-y-6">
        {messages.map((m, i) => (
          <div key={i} className={`flex gap-3 ${m.role === 'user' ? 'flex-row-reverse' : ''}`}>
            <div className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 ${m.role === 'assistant' ? 'bg-blue-100 text-blue-600' : 'bg-slate-200 text-slate-600'}`}>
              {m.role === 'assistant' ? <Bot size={16} /> : <User size={16} />}
            </div>
            <div className={`p-4 rounded-2xl max-w-[80%] text-sm ${m.role === 'assistant' ? 'bg-slate-100 text-slate-800' : 'bg-blue-600 text-white shadow-md'}`}>
              {m.content}
            </div>
          </div>
        ))}
      </div>
      <div className="p-4 border-t bg-slate-50 flex gap-3">
        <input
          className="flex-1 border rounded-lg px-4 py-2 outline-none focus:ring-2 focus:ring-blue-500 bg-white"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask about data health, lineage, or optimization..."
          onKeyPress={(e) => e.key === 'Enter' && sendMessage()}
        />
        <button onClick={sendMessage} className="bg-blue-600 text-white p-2 rounded-lg hover:bg-blue-700 transition-all">
          <Send size={20} />
        </button>
      </div>
    </div>
  );
}
