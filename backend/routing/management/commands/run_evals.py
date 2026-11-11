import json
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from routing.evals import runner

RESULTS = Path(settings.BASE_DIR) / "evals" / "results"


class Command(BaseCommand):
    help = "Run the AI evaluation suites against one or more provider:model targets and write a report."

    def add_arguments(self, parser):
        parser.add_argument("--target", action="append", help="provider:model, e.g. groq:openai/gpt-oss-120b. Repeatable.")
        parser.add_argument("--suite", action="append", choices=["trip", "assistant"], help="Default: both.")
        parser.add_argument("--only", action="append", help="Run only these case ids.")
        parser.add_argument("--delay", type=float, default=1.0, help="Seconds to wait between cases.")
        parser.add_argument("--name", default="latest", help="Report file name.")
        parser.add_argument("--combine", action="append", help="Merge saved reports by name instead of running. Repeatable.")
        parser.add_argument("--rescore", action="store_true", help="With --combine: re-check saved chat answers against the current cases.")

    def handle(self, *args, **opts):
        name = opts["name"]

        def save(report: dict) -> str:
            report["ran_at"] = datetime.now(timezone.utc).isoformat()
            RESULTS.mkdir(parents=True, exist_ok=True)
            (RESULTS / f"{name}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
            table = runner.markdown(report)
            (RESULTS / f"{name}.md").write_text(table)
            return table

        def log(line: str) -> None:
            self.stdout.write(line)
            self.stdout.flush()

        if opts["combine"]:
            report = runner.combine([json.loads((RESULTS / f"{n}.json").read_text()) for n in opts["combine"]])
            if opts["rescore"]:
                report = runner.rescore(report)
        else:
            targets = opts["target"] or [f"{p}:" for p in settings.AI_PROVIDERS]
            report = runner.run(targets, opts["suite"] or ["trip", "assistant"], set(opts["only"] or []), opts["delay"], log=log, save=save)
        self.stdout.write("\n" + save(report))
