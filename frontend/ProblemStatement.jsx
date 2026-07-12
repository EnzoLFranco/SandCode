export default function ProblemStatement({ problem }) {
  if (!problem) {
    return <p className="empty-state">Selecione um problema na lista ao lado.</p>;
  }

  return (
    <div className="statement">
      <p className="statement__eyebrow">
        Problema · {problem.difficulty}
      </p>
      <h1 className="statement__title">{problem.title}</h1>
      <p className="statement__body">{problem.description}</p>

      {problem.examples.length > 0 && (
        <div className="examples">
          <p className="examples__heading">Exemplos</p>
          {problem.examples.map((example, index) => (
            <div className="example-card" key={index}>
              <div className="example-card__row">
                <span className="example-card__label">entrada</span>
                <span className="example-card__value">{example.stdin || "(vazio)"}</span>
              </div>
              <div className="example-card__row">
                <span className="example-card__label">saída</span>
                <span className="example-card__value">{example.expected_output}</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
