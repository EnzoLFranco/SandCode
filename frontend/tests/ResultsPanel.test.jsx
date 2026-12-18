import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import ResultsPanel from "../ResultsPanel.jsx";

afterEach(() => {
  cleanup();
});

function makeResult(overrides = {}) {
  return {
    all_passed: true,
    passed_count: 1,
    total_count: 1,
    status: "completed",
    time_ms: 12,
    memory_mb: 45.2,
    results: [
      {
        stdin: "2 3",
        expected_output: "5",
        actual_output: "5\n",
        passed: true,
        stderr: "",
        timed_out: false,
      },
    ],
    ...overrides,
  };
}

describe("ResultsPanel", () => {
  it("renders time_ms and memory_mb with units when present", () => {
    render(<ResultsPanel result={makeResult()} />);

    expect(screen.getByText("12 ms")).toBeInTheDocument();
    expect(screen.getByText("45.2 MB")).toBeInTheDocument();
  });

  it("renders an em dash for null metrics", () => {
    render(
      <ResultsPanel
        result={makeResult({ time_ms: null, memory_mb: null })}
      />
    );

    expect(screen.getAllByText("—")).toHaveLength(2);
    expect(screen.queryByText(/ms$/)).not.toBeInTheDocument();
    expect(screen.queryByText(/MB$/)).not.toBeInTheDocument();
  });

  it("renders an em dash for missing metrics", () => {
    const legacyResult = makeResult();
    delete legacyResult.time_ms;
    delete legacyResult.memory_mb;
    delete legacyResult.status;

    render(<ResultsPanel result={legacyResult} />);

    expect(screen.getAllByText("—")).toHaveLength(2);
  });

  it("shows timeout status alongside metrics", () => {
    render(
      <ResultsPanel
        result={makeResult({
          all_passed: false,
          passed_count: 0,
          status: "timeout",
          time_ms: 5000,
          memory_mb: null,
          results: [
            {
              stdin: "1",
              expected_output: "1",
              actual_output: "",
              passed: false,
              stderr: "Tempo limite de 5s excedido.",
              timed_out: true,
            },
          ],
        })}
      />
    );

    expect(screen.getByText("5000 ms")).toBeInTheDocument();
    expect(screen.getByText("—")).toBeInTheDocument();
    expect(screen.getByText(/status:\s*timeout/i)).toBeInTheDocument();
  });

  it("shows error status alongside metrics", () => {
    render(
      <ResultsPanel
        result={makeResult({
          all_passed: false,
          passed_count: 0,
          status: "error",
          time_ms: 8,
          memory_mb: 24.7,
        })}
      />
    );

    expect(screen.getByText("8 ms")).toBeInTheDocument();
    expect(screen.getByText("24.7 MB")).toBeInTheDocument();
    expect(screen.getByText(/status:\s*error/i)).toBeInTheDocument();
  });

  it("renders a legacy result without metrics or status without crashing", () => {
    const legacyResult = makeResult();
    delete legacyResult.time_ms;
    delete legacyResult.memory_mb;
    delete legacyResult.status;

    render(<ResultsPanel result={legacyResult} />);

    expect(screen.getByText("1/1 casos passaram")).toBeInTheDocument();
    expect(screen.getByText("caso 1")).toBeInTheDocument();
    expect(screen.getAllByText("—")).toHaveLength(2);
  });

  it("preserves per-case results display and request error rendering", () => {
    render(
      <ResultsPanel
        result={makeResult({
          all_passed: false,
          passed_count: 0,
          results: [
            {
              stdin: "2 3",
              expected_output: "5",
              actual_output: "",
              passed: false,
              stderr: "NameError: name 'x' is not defined",
              timed_out: true,
            },
          ],
        })}
      />
    );

    expect(screen.getByText("0/1 casos passaram")).toBeInTheDocument();
    expect(screen.getByText("caso 1")).toBeInTheDocument();
    expect(screen.getByText("2 3")).toBeInTheDocument();
    expect(screen.getByText("5")).toBeInTheDocument();
    expect(screen.getByText("(sem saída)")).toBeInTheDocument();
    expect(
      screen.getByText("NameError: name 'x' is not defined")
    ).toBeInTheDocument();
    expect(screen.getByText("tempo limite excedido")).toBeInTheDocument();

    cleanup();
    render(<ResultsPanel error="Falha ao executar" />);
    expect(screen.getByText("Erro: Falha ao executar")).toBeInTheDocument();
  });
});
