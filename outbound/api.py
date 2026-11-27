"""FastAPI surface for Maya Outbound (simulation mode only)."""
import os

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from .config import load_business_config
from .engine import CampaignConfig, CampaignEngine, compute_metrics
from .store import CampaignStore

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def create_app(data_dir=None, business=None) -> FastAPI:
    data_dir = data_dir or os.environ.get("MAYA_DATA_DIR") or os.path.join(BASE, "data")
    store = CampaignStore(data_dir)
    business = business if business is not None else load_business_config()

    app = FastAPI(title="Maya Outbound (Simulation)")
    app.state.store = store
    app.state.business = business

    @app.get("/")
    def dashboard():
        path = os.path.join(BASE, "web", "dashboard.html")
        if os.path.exists(path):
            return FileResponse(path, media_type="text/html")
        return JSONResponse(status_code=404,
                            content={"error": {"code": "no_dashboard",
                                               "message": "Dashboard file not found."}})

    @app.get("/api/health")
    def health():
        return {"ok": True, "simulation": True, "telephony": None,
                "business": business.get("name")}

    @app.post("/api/leads")
    async def import_leads(request: Request):
        try:
            body = await request.json()
        except Exception:
            return JSONResponse(status_code=400,
                                content={"error": {"code": "bad_json",
                                                   "message": "Request body must be JSON."}})
        if isinstance(body, list):
            leads, dnc = body, []
        elif isinstance(body, dict):
            leads = body.get("leads") or []
            dnc = body.get("do_not_call") or []
        else:
            return JSONResponse(status_code=400,
                                content={"error": {"code": "bad_body",
                                                   "message": "Body must be a list or {leads: [...]}."}})
        engine = CampaignEngine(store, business)
        report = engine.import_leads(leads, do_not_call=dnc)
        return {"ok": True,
                "accepted_count": len(report["accepted"]),
                "rejected_count": len(report["rejected"]),
                "accepted": report["accepted"],
                "rejected": report["rejected"]}

    @app.post("/api/campaigns/run")
    async def run_campaign(request: Request):
        try:
            body = await request.json()
        except Exception:
            body = {}
        if not isinstance(body, dict):
            body = {}
        config = CampaignConfig(
            max_attempts=int(body.get("max_attempts") or 2),
            retry_gap_seconds=int(body.get("retry_gap_seconds", 3600)),
            topic=body.get("topic") or "",
        )
        engine = CampaignEngine(store, business, config=config)
        metrics = engine.run()
        return {"ok": True, "metrics": metrics}

    @app.get("/api/metrics")
    def metrics():
        return {"ok": True, **compute_metrics(store)}

    @app.get("/api/calls")
    def calls():
        rows = store.calls()
        return {"ok": True, "count": len(rows), "calls": rows}

    @app.get("/api/leads")
    def leads():
        rows = store.leads()
        return {"ok": True, "count": len(rows), "leads": rows}

    @app.get("/api/appointments")
    def appointments():
        rows = store.appointments()
        return {"ok": True, "count": len(rows), "appointments": rows}

    return app


app = create_app()
