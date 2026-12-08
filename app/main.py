from fastapi import FastAPI

from app.body_analysis_api import router as body_analysis_router

app = FastAPI(
    title="THE FIT AI",
    version="0.1.0",
)


app.include_router(body_analysis_router)


@app.get("/health")
def health():
    return {"status": "UP"}
