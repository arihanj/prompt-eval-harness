"""Record demo_cache/ from one live run of every task, so DEMO_MODE can replay it with no API key.

Needs ANTHROPIC_API_KEY in .env. Run from the repo root: python scripts/record_demo.py
Re-running only calls the API for prompts or cases that changed.
"""
from evalh.cache import DEMO_DIR
from evalh.cli import settings
from evalh.judge import judge_check
from evalh.loader import find_tasks, load_task
from evalh.runner import Caller, run_task


def main() -> None:
    _, subject_model, judge_model = settings()
    caller = Caller(demo=False, cache_dir=DEMO_DIR)
    for path in find_tasks():
        task = load_task(path)
        result = run_task(task, caller, subject_model, judge_model if task.config.judge else None)
        if task.config.judge:  # record the --judge-check re-judgements too
            judge_check(caller, judge_model, task.config.judge.rubric, task.cases, result.results)
        errors = sum(1 for r in result.results if r.error)
        print(f"{task.name}: {len(result.results)} answers, {errors} errors")
    print(f"{caller.api_calls} API calls. demo_cache/ now holds {len(list(DEMO_DIR.glob('*.json')))} responses.")


if __name__ == "__main__":
    main()
