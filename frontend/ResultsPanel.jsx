const EMPTY_METRIC = "—";

function formatTime(timeMs) {
  if (typeof timeMs !== "number" || !Number.isFinite(timeMs)) {
    return EMPTY_METRIC;
  }
  return `${timeMs} ms`;
}

function formatMemory(memoryMb) {
  if (typeof memoryMb !== "number" || !Number.isFinite(memoryMb)) {
    return EMPTY_METRIC;
  }
  return `${memoryMb.toFixed(1)} MB`;
}

export default function ResultsPanel({ result, error }) {
  if (error) {
    return (
      <div className="results-panel">
        <div className="results-summary">
          <span className="results-summary__text" data-passed="false">
            Erro: {error}
          </span>
        </div>
      </div>
    );
  }

  if (!result) {
    return null;
  }

  const caseResults = Array.isArray(result.results) ? result.results : [];

  return (
    <div className="results-panel">
      <div className="results-summary">
        <span className="results-summary__dots">
          {caseResults.map((r, i) => (
            <span
              key={i}
              className="result-dot"
              data-passed={r.passed}
              aria-hidden="true"
            />
          ))}
        </span>
        <span
          className="results-summary__text"
          data-passed={result.all_passed}
        >
          {result.passed_count}/{result.total_count} casos passaram
        </span>
        <span
          className="results-metrics"
          aria-label="Métricas de execução"
        >
          <span className="results-metric">
            <span className="results-metric__label">tempo</span>
            <span className="results-metric__value">
              {formatTime(result.time_ms)}
            </span>
          </span>
          <span className="results-metric">
            <span className="results-metric__label">memória</span>
            <span className="results-metric__value">
              {formatMemory(result.memory_mb)}
            </span>
          </span>
          {result.status && (
            <span className="results-status" data-status={result.status}>
              {`status: ${result.status}`}
            </span>
          )}
        </span>
      </div>

      {caseResults.map((r, i) => (
        <div className="result-case" key={i}>
          <div className="result-case__head">
            <span>{r.passed ? "✓" : "✗"}</span>
            <span>caso {i + 1}</span>
          </div>
          <div className="result-case__row">
            <strong>entrada</strong>
            <span>{r.stdin || "(vazio)"}</span>
          </div>
          <div className="result-case__row">
            <strong>esperado</strong>
            <span>{r.expected_output}</span>
          </div>
          <div className="result-case__row" data-diff={!r.passed}>
            <strong>obtido</strong>
            <span>{r.actual_output.trim() || "(sem saída)"}</span>
          </div>
          {r.stderr && (
            <div className="result-case__row" data-diff="true">
              <strong>erro</strong>
              <span>{r.stderr.trim()}</span>
            </div>
          )}
          {r.timed_out && (
            <div className="result-case__row" data-diff="true">
              <strong>status</strong>
              <span>tempo limite excedido</span>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
