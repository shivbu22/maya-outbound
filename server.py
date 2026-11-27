"""Run the Maya Outbound API (simulation mode only).

    python server.py    # serves on http://127.0.0.1:8766
"""
from outbound.api import app

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8766)
