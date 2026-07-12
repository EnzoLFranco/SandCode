export default function ProblemList({ problems, selectedSlug, solvedSlugs, onSelect }) {
  if (problems.length === 0) {
    return <p className="empty-state">Nenhum problema cadastrado ainda.</p>;
  }

  return (
    <ul className="problem-list">
      {problems.map((problem) => (
        <li key={problem.slug}>
          <button
            type="button"
            className="problem-item"
            aria-current={problem.slug === selectedSlug}
            onClick={() => onSelect(problem.slug)}
          >
            <span
              className="problem-item__status"
              data-state={solvedSlugs.has(problem.slug) ? "solved" : "pending"}
              aria-hidden="true"
            />
            <span className="problem-item__title">{problem.title}</span>
            <span className="difficulty-tag" data-level={problem.difficulty}>
              {problem.difficulty}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}
