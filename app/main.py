from fastapi import FastAPI

from app.config import Settings

app = FastAPI(title="QR Video")
app.state.settings = Settings()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
