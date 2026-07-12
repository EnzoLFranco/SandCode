import { useEffect, useState } from "react";
import { getProblem, listProblems, submitProblem } from "./api.js";
import CodeEditor from "./components/CodeEditor.jsx";
import ProblemList from "./components/ProblemList.jsx";
import ProblemStatement from "./components/ProblemStatement.jsx";
import ResultsPanel from "./components/ResultsPanel.jsx";

const STARTER_CODE = "# escreva sua solução aqui\n";

export default function App() {
  const [problems, setProblems] = useState([]);
  const [selectedSlug, setSelectedSlug] = useState(null);
  const [problem, setProblem] = useState(null);
  const [code, setCode] = useState(STARTER_CODE);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [isRunning, setIsRunning] = useState(false);
  const [solvedSlugs, setSolvedSlugs] = useState(new Set());
  const [loadError, setLoadError] = useState(null);

  // Carrega a lista de problemas ao abrir a página
  useEffect(() => {
    listProblems()
      .then((data) => {
        setProblems(data);
        if (data.length > 0) {
          setSelectedSlug(data[0].slug);
        }
      })
      .catch((err) => setLoadError(err.message));
  }, []);

  // Carrega o enunciado sempre que o problema selecionado muda
  useEffect(() => {
    if (!selectedSlug) return;
    setResult(null);
    setError(null);
    setCode(STARTER_CODE);
    getProblem(selectedSlug)
      .then(setProblem)
      .catch((err) => setLoadError(err.message));
  }, [selectedSlug]);

  async function handleRun() {
    if (!selectedSlug) return;
    setIsRunning(true);
    setError(null);
    try {
      const data = await submitProblem(selectedSlug, code);
      setResult(data);
      if (data.all_passed) {
        setSolvedSlugs((prev) => new Set(prev).add(selectedSlug));
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setIsRunning(false);
    }
  }

  if (loadError) {
    return (
      <div className="empty-state">
        Não foi possível conectar à API em http://127.0.0.1:8000.
        <br />
        Confirme que o backend está rodando (uvicorn main:app --reload).
        <br />
        <span style={{ color: "var(--text-faint)" }}>{loadError}</span>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="app-brand">
          <p className="app-brand__title">plataforma-exercicios</p>
          <p className="app-brand__subtitle">pratique lógica, um problema por vez</p>
        </div>
        <ProblemList
          problems={problems}
          selectedSlug={selectedSlug}
          solvedSlugs={solvedSlugs}
          onSelect={setSelectedSlug}
        />
      </aside>

      <main className="workspace">
        <ProblemStatement problem={problem} />

        <div className="editor-column">
          <CodeEditor
            value={code}
            onChange={setCode}
            onRun={handleRun}
            isRunning={isRunning}
          />
          <ResultsPanel result={result} error={error} />
        </div>
      </main>
    </div>
  );
}
