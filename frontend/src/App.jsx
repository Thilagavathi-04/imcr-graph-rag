import { useEffect, useState } from "react";
import "./App.css";
import { api } from "./api.js";
import Sidebar from "./components/Sidebar.jsx";
import AssistantSection from "./sections/AssistantSection.jsx";
import EvaluationSection from "./sections/EvaluationSection.jsx";
import GraphSection from "./sections/GraphSection.jsx";
import PipelinesSection from "./sections/PipelinesSection.jsx";

export default function App() {
  const [section, setSection] = useState("assistant");
  const [status, setStatus] = useState(null);

  useEffect(() => {
    const load = () => api.status().then(setStatus).catch(() => setStatus(null));
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, []);

  return (
    <div className="layout">
      <Sidebar active={section} onSelect={setSection} status={status} />
      <main className="main">
        {/* Assistant stays mounted so the conversation survives section switches */}
        <div className={section === "assistant" ? "section-host" : "section-host hidden"}>
          <AssistantSection kgVersion={status?.kg_version} />
        </div>
        {section === "graph" && <GraphSection />}
        {section === "evaluation" && <EvaluationSection />}
        {section === "pipelines" && <PipelinesSection status={status} />}
      </main>
    </div>
  );
}
