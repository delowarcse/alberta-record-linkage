"""Command line interface: linkage synth | run | evaluate | report | init."""

from __future__ import annotations

import argparse
import sys
from importlib import resources
from pathlib import Path

from linkage import __version__
from linkage.config import ConfigError, load_config


def _cmd_synth(args) -> int:
    from linkage import synth

    paths = synth.write(args.out, seed=args.seed, population=args.population, scale=args.scale)
    for name, p in paths.items():
        print(f"wrote {name}: {p}")
    return 0


def _cmd_run(args) -> int:
    from linkage import pipeline

    pipeline.run(load_config(args.config))
    return 0


def _cmd_evaluate(args) -> int:
    from linkage import pipeline

    pipeline.evaluate_run(load_config(args.config))
    return 0


def _cmd_report(args) -> int:
    from linkage import report

    cfg = load_config(args.config, check_files=False)
    path = report.build(cfg, Path(args.out) if args.out else None)
    print(f"wrote report: {path}")
    return 0


def _cmd_init(args) -> int:
    out = Path(args.out)
    if out.exists() and not args.force:
        print(f"{out} already exists; pass --force to overwrite", file=sys.stderr)
        return 1
    text = resources.files("linkage.data").joinpath("config_template.yaml").read_text("utf-8")
    out.write_text(text, encoding="utf-8")
    print(f"wrote config template: {out}. Edit the paths and column names, then run:")
    print(f"  linkage run --config {out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="linkage",
        description="Privacy-by-design deterministic and probabilistic record linkage.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("synth", help="generate seeded synthetic cross-sector data")
    s.add_argument("--out", default="data/synthetic/full", help="output folder")
    s.add_argument("--seed", type=int, default=42)
    s.add_argument("--population", type=int, default=30_000, help="number of fake people")
    s.add_argument(
        "--scale", type=float, default=1.0, help="row multiplier (1.0 = 50k/20k/10k rows)"
    )
    s.set_defaults(func=_cmd_synth)

    for name, func, helptext in (
        ("run", _cmd_run, "standardize, extract, link and cluster"),
        ("evaluate", _cmd_evaluate, "score a finished run against ground truth"),
    ):
        c = sub.add_parser(name, help=helptext)
        c.add_argument("--config", required=True, help="path to the YAML config")
        c.set_defaults(func=func)

    r = sub.add_parser("report", help="write the HTML linkage quality report")
    r.add_argument("--config", required=True)
    r.add_argument("--out", help="HTML file (default: <output_dir>/report.html)")
    r.set_defaults(func=_cmd_report)

    i = sub.add_parser("init", help="write a config template to start linking your own data")
    i.add_argument("--out", default="linkage.yaml")
    i.add_argument("--force", action="store_true")
    i.set_defaults(func=_cmd_init)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ConfigError, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
