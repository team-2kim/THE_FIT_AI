from fastapi import FastAPI

from app.api.styling_reports import router as styling_reports_router
from app.api.virtual_fittings import router as virtual_fittings_router
from app.body_analysis_api import router as body_analysis_router
from app.virtual_try_on_api import router as virtual_try_on_router

app = FastAPI(
    title="THE FIT AI",
    version="0.1.0",
)


app.include_router(body_analysis_router)
app.include_router(virtual_try_on_router)
app.include_router(virtual_fittings_router)
app.include_router(styling_reports_router)


@app.get("/health")
def health():
    return {"status": "UP"}
