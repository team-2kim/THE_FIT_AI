from fastapi import FastAPI

from app.body_analysis_api import router as body_analysis_router
from app.virtual_try_on_api import router as virtual_try_on_router

app = FastAPI(
    title="THE FIT AI",
    version="0.1.0",
)


app.include_router(body_analysis_router)
app.include_router(virtual_try_on_router)


@app.get("/health")
def health():
    return {"status": "UP"}
