import Editor from "@monaco-editor/react";

export default function CodeEditor({ value, onChange, onRun, isRunning }) {
  return (
    <div className="editor-pane">
      <div className="editor-toolbar">
        <span className="editor-toolbar__label">solucao.py</span>
        <button
          type="button"
          className="run-button"
          onClick={onRun}
          disabled={isRunning}
        >
          {isRunning ? "Rodando..." : "▶ Rodar testes"}
        </button>
      </div>
      <div className="editor-container">
        <Editor
          language="python"
          theme="vs-dark"
          value={value}
          onChange={(newValue) => onChange(newValue ?? "")}
          options={{
            fontFamily: "JetBrains Mono, monospace",
            fontSize: 13,
            minimap: { enabled: false },
            scrollBeyondLastLine: false,
            automaticLayout: true,
            padding: { top: 16 },
          }}
        />
      </div>
    </div>
  );
}
