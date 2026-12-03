"""CLI for Maya Outbound (simulation mode only).

    python cli.py demo
    python cli.py import --leads sample_leads.json --data-dir data
    python cli.py run    --data-dir data
    python cli.py metrics --data-dir data
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from outbound.config import load_business_config
from outbound.engine import CampaignConfig, CampaignEngine, compute_metrics
from outbound.store import CampaignStore

BASE = os.path.dirname(os.path.abspath(__file__))


def _engine(data_dir, args=None):
    store = CampaignStore(data_dir)
    config = CampaignConfig(
        max_attempts=getattr(args, "max_attempts", 2) or 2,
        retry_gap_seconds=getattr(args, "retry_gap_seconds", 3600),
        topic=getattr(args, "topic", "") or "",
    )
    return CampaignEngine(store, load_business_config(), config=config), store


def cmd_import(args):
    try:
        with open(args.leads) as f:
            payload = json.load(f)
    except OSError as exc:
        print(f"error: cannot read leads file {args.leads}: {exc.strerror or exc}",
              file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: leads file {args.leads} is not valid JSON: {exc}",
              file=sys.stderr)
        return 2
    if isinstance(payload, dict):
        leads, dnc = payload.get("leads") or [], payload.get("do_not_call") or []
    else:
        leads, dnc = payload, []
    engine, _store = _engine(args.data_dir, args)
    report = engine.import_leads(leads, do_not_call=dnc)
    print(f"accepted: {len(report['accepted'])}")
    for row in report["accepted"]:
        print(f"  + {row['name']} ({row['phone']}) queued")
    print(f"rejected: {len(report['rejected'])}")
    for item in report["rejected"]:
        lead = item["lead"] if isinstance(item["lead"], dict) else {}
        print(f"  - {lead.get('name', '?')} ({lead.get('phone', '?')}): {item['reason']}")
    return 0


def cmd_run(args):
    engine, store = _engine(args.data_dir, args)
    metrics = engine.run()
    print(json.dumps(metrics, indent=2))
    return 0


def cmd_metrics(args):
    _engine_obj, store = _engine(args.data_dir, args)
    print(json.dumps(compute_metrics(store), indent=2))
    return 0


def cmd_demo(args):
    import tempfile
    data_dir = args.data_dir or tempfile.mkdtemp(prefix="maya-outbound-demo-")
    print(f"== Maya Outbound DEMO (simulation only, data dir: {data_dir}) ==")
    args.leads = os.path.join(BASE, "sample_leads.json")
    args.data_dir = data_dir
    cmd_import(args)
    print("== running campaign ==")
    cmd_run(args)
    _e, store = _engine(data_dir, args)
    print("== appointments booked ==")
    for appt in store.appointments():
        print(f"  * {appt['name']} ({appt['phone']}) — {appt['when']} — {appt['topic']}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Maya Outbound (simulation only)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_import = sub.add_parser("import", help="import a leads JSON file")
    p_import.add_argument("--leads", required=True)
    p_import.add_argument("--data-dir", default=os.path.join(BASE, "data"))
    p_import.set_defaults(fn=cmd_import)

    p_run = sub.add_parser("run", help="run the campaign over queued leads")
    p_run.add_argument("--data-dir", default=os.path.join(BASE, "data"))
    p_run.add_argument("--max-attempts", type=int, default=2)
    p_run.add_argument("--retry-gap-seconds", type=int, default=3600)
    p_run.add_argument("--topic", default="")
    p_run.set_defaults(fn=cmd_run)

    p_metrics = sub.add_parser("metrics", help="print campaign metrics")
    p_metrics.add_argument("--data-dir", default=os.path.join(BASE, "data"))
    p_metrics.set_defaults(fn=cmd_metrics)

    p_demo = sub.add_parser("demo", help="end-to-end demo with sample leads")
    p_demo.add_argument("--data-dir", default=None)
    p_demo.add_argument("--max-attempts", type=int, default=2)
    p_demo.add_argument("--retry-gap-seconds", type=int, default=3600)
    p_demo.add_argument("--topic", default="")
    p_demo.set_defaults(fn=cmd_demo)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
