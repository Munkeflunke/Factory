"""The models Factory uses and their standard prices. Change a model here only."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

REFINE = "gpt-4.1-mini"
CODING = "gpt-6.2-sol"
REVIEW = "gpt-5.4-mini"
EFFORT = "medium"
REVIEW_EFFORT = "medium"

# US dollars per million tokens: input, cached input, cache write, output.
# Read from OpenAI's price list on 16 December 2026. Estimates only.
PRICES = {
    "gpt-4.1-mini": (0.40, 0.10, 0.40, 1.60),
    "gpt-5.4-mini": (0.75, 0.075, 0.75, 4.50),
    "gpt-6.2-sol": (2.00, 0.10, 2.50, 10.00),
    "gpt-6.2-astra": (8.00, 0.40, 10.00, 40.00),
}


def cost(model, input_tokens, cached, written, output_tokens):
    """Estimated dollars, or None for a model without a known price."""
    if model not in PRICES:
        return None
    fresh, read, write, output = PRICES[model]
    return ((input_tokens - cached - written) * fresh + cached * read + written * write
            + output_tokens * output) / 1_000_000


def usage(path):
    """Token use per issue, read without changing the runner database."""
    queries = (
        ("Codex", "SELECT r.task_id, u.model, COUNT(*), SUM(u.input_tokens), SUM(u.cached_tokens), "
                  "SUM(u.written_tokens), SUM(u.output_tokens) FROM model_usage u JOIN runs r USING(run_id) "
                  "GROUP BY r.task_id, u.model ORDER BY MAX(u.id) DESC LIMIT 5"),
        ("Review", "SELECT repo || '#' || issue, model, COUNT(input_tokens), SUM(input_tokens), 0, 0, "
                   "SUM(output_tokens) FROM advisory_reviews WHERE input_tokens IS NOT NULL "
                   "GROUP BY repo, issue, model ORDER BY MAX(rowid) DESC LIMIT 5"))
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for step, query in queries:
            try:
                rows = db.execute(query).fetchall()
            except sqlite3.OperationalError:  # Nothing recorded yet.
                continue
            for task, model, count, *tokens in rows:
                price = cost(model, *tokens)
                yield (f"{task} | {step} x{count} | {model} | {tokens[0]:,} in ({tokens[1]:,} cached) | "
                       f"{tokens[3]:,} out | " + ("price unknown" if price is None else f"about ${price:.4f}"))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        print(*usage(sys.argv[1]), sep="\n")
    else:
        print(f"FACTORY_REFINEMENT_MODEL={REFINE}\nFACTORY_REVIEW_MODEL={REVIEW}")
